"""The calls to the models (OpenAI-compatible API), against a made-up server on this machine: no real model and no real key.

The key of the tests is fictitious. What matters: what is sent, what is read, and that the key never leaks.
"""

from __future__ import annotations

import json
import logging
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from data.pipelines import rag as pipeline
from data.process import rag

KEY = "fictitious-key-123456789-do-not-leak"


class Server:
    """A made-up compatible API. ``answers[path]`` = (status, body, extra headers). It records every request."""

    def __init__(self):
        outer = self
        self.requests, self.answers = [], {}

        class Handler(BaseHTTPRequestHandler):
            def handle_any(self):
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                outer.requests.append({"method": self.command, "path": self.path, "headers": dict(self.headers), "body": json.loads(raw) if raw else None})
                status, body, extra = outer.answers.get(self.path, (404, {"error": "no such path"}, {}))
                data = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                for name, value in {"Content-Type": "application/json", **extra}.items():
                    self.send_header(name, value)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_GET = do_POST = handle_any

            def log_message(self, *args):
                pass

        self.http = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.http.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.http.server_address[1]}/v1"

    def close(self):
        self.http.shutdown()
        self.http.server_close()


@pytest.fixture
def server(monkeypatch):
    made = Server()
    made.answers = {
        "/v1/embeddings": (200, {"data": [{"embedding": [0.25, -0.5, 1.0]}]}, {}),
        "/v1/chat/completions": (200, {"choices": [{"message": {"role": "assistant", "content": "  Respuesta ficticia del modelo.  "}}]}, {}),
        "/v1/models": (200, {"data": [{"id": "modelo-b"}, {"id": "modelo-a"}]}, {}),
    }
    for name, value in (("LLM_BASE_URL", made.url + "/"), ("LLM_API_KEY", KEY), ("EMBEDDING_MODEL_ID", "fictitious-embedding"), ("GENERATION_MODEL_ID", "fictitious-chat")):
        monkeypatch.setenv(name, value)
    monkeypatch.setenv("no_proxy", "127.0.0.1,localhost")
    yield made
    made.close()


def test_embed_posts_the_model_and_the_text_with_the_key_and_reads_the_vector(server):
    assert rag.embed("Texto ficticio con ñ y tildes: según") == [0.25, -0.5, 1.0]
    (sent,) = server.requests
    assert (sent["method"], sent["path"]) == ("POST", "/v1/embeddings")
    assert sent["body"] == {"model": "fictitious-embedding", "input": "Texto ficticio con ñ y tildes: según"}
    assert sent["headers"]["Authorization"] == f"Bearer {KEY}"


def test_generation_posts_the_instructions_and_the_question_at_temperature_zero(server):
    assert pipeline.generate_answer("¿Pregunta ficticia?", []) == "Respuesta ficticia del modelo."
    (sent,) = server.requests
    system, message = pipeline.build_prompt("¿Pregunta ficticia?", [])
    assert (sent["method"], sent["path"]) == ("POST", "/v1/chat/completions")
    assert sent["body"] == {"model": "fictitious-chat", "temperature": 0, "messages": [{"role": "system", "content": system}, {"role": "user", "content": message}]}
    assert sent["headers"]["Authorization"] == f"Bearer {KEY}"


def test_the_two_models_are_asked_by_their_own_ids(server):
    rag.embed("texto")
    pipeline.generate_answer("pregunta", [])
    assert [request["body"]["model"] for request in server.requests] == ["fictitious-embedding", "fictitious-chat"]


def test_the_ids_the_access_offers_can_be_listed(server, capsys):
    assert rag.list_models() == ["modelo-a", "modelo-b"]
    assert server.requests[0]["method"] == "GET" and server.requests[0]["body"] is None
    assert rag.main(["--list-models"]) == 0 and capsys.readouterr().out == "modelo-a\nmodelo-b\n"


@pytest.mark.parametrize("status, hint", [(401, "check LLM_API_KEY"), (403, "may not use that model"), (404, "check LLM_BASE_URL and the model ID"), (429, "no quota left"), (500, "HTTP 500")])
def test_a_refusal_is_explained_without_the_key_or_what_the_server_said(server, caplog, status, hint):
    server.answers["/v1/embeddings"] = (status, {"error": f"you sent the key {KEY} and SERVER-INTERNAL-TEXT"}, {})
    with caplog.at_level(logging.DEBUG), pytest.raises(rag.KnowledgeBaseError, match=hint) as failure:
        rag.embed("texto")
    for secret in (KEY, "SERVER-INTERNAL-TEXT"):
        assert secret not in str(failure.value) and secret not in caplog.text
    assert failure.value.__cause__ is None and failure.value.__suppress_context__  # no chained traceback that could print them


def test_a_redirect_is_refused_and_the_key_never_reaches_the_other_address(server, monkeypatch):
    other = Server()
    other.answers["/steal"] = (200, {"data": [{"embedding": [1.0]}]}, {})
    try:
        for status in (301, 302, 303, 307, 308):
            server.answers["/v1/embeddings"] = (status, {}, {"Location": other.url.replace("/v1", "/steal")})
            with pytest.raises(rag.KnowledgeBaseError, match=f"HTTP {status}"):
                rag.embed("texto")
        assert other.requests == []
    finally:
        other.close()


@pytest.mark.parametrize("body, match", [(b"<html>gateway</html>", "not JSON"), ({"data": []}, "expected form"), ({"other": 1}, "expected form"), ([1], "expected form"),
                                         ({"data": [{"embedding": []}]}, "usable vector")])
def test_an_unusable_answer_of_the_embedding_model_is_an_error(server, body, match):
    server.answers["/v1/embeddings"] = (200, body, {})
    with pytest.raises(rag.KnowledgeBaseError, match=match):
        rag.embed("texto")


@pytest.mark.parametrize("body, match", [({"choices": []}, "expected form"), ({"choices": [{"message": {}}]}, "expected form"),
                                         ({"choices": [{"message": {"content": None}}]}, "wrote nothing"), ({"choices": [{"message": {"content": "  "}}]}, "wrote nothing")])
def test_an_unusable_answer_of_the_generation_model_is_an_error(server, body, match):
    server.answers["/v1/chat/completions"] = (200, body, {})
    with pytest.raises(rag.KnowledgeBaseError, match=match):
        pipeline.generate_answer("pregunta", [])


@pytest.mark.parametrize("address", ["http://models.example.test/v1", "ftp://models.example.test/v1", "models.example.test/v1", "https://", "http://127.0.0.1.example.test/v1"])
def test_the_key_never_travels_unprotected(server, monkeypatch, address):
    monkeypatch.setenv("LLM_BASE_URL", address)
    with pytest.raises(rag.KnowledgeBaseError, match="https://"):
        rag.embed("texto")
    assert server.requests == []


@pytest.mark.parametrize("missing", [("LLM_BASE_URL",), ("LLM_API_KEY",), ("LLM_BASE_URL", "LLM_API_KEY")])
def test_a_missing_setting_is_named_and_nothing_is_sent(server, monkeypatch, missing):
    for name in missing:
        monkeypatch.delenv(name)
    with pytest.raises(rag.KnowledgeBaseError, match=" and ".join(missing) + " not set"):
        rag.embed("texto")
    assert server.requests == []


def test_a_server_that_cannot_be_reached_is_a_clear_error_without_the_key(server, monkeypatch):
    monkeypatch.setenv("LLM_BASE_URL", "http://127.0.0.1:1/v1")
    with pytest.raises(rag.KnowledgeBaseError, match="cannot be reached") as failure:
        rag.embed("texto")
    assert KEY not in str(failure.value)


def test_a_key_with_a_line_break_never_shows_up_in_an_error(server, monkeypatch):
    monkeypatch.setenv("LLM_API_KEY", "fictitious\nbroken-key-do-not-leak")
    with pytest.raises(rag.KnowledgeBaseError) as failure:
        rag.embed("texto")
    assert "broken-key" not in str(failure.value)


def test_a_slow_model_is_given_up_on(server, monkeypatch):
    seen = {}

    class Slow:
        def open(self, request, timeout):
            seen["timeout"] = timeout
            raise TimeoutError("too slow")

    monkeypatch.setattr(rag.urllib.request, "build_opener", lambda *handlers: Slow())
    with pytest.raises(rag.KnowledgeBaseError, match="TimeoutError"):
        rag.embed("texto")
    assert seen["timeout"] == rag.MODEL_TIMEOUT_SECONDS


def test_the_whole_path_with_the_real_documents_and_a_made_up_server(server, monkeypatch, caplog, capsys):
    """setup() -> retrieve() -> generate_answer() with the four real documents: only the two models are the made-up server's. Qdrant in memory."""
    from qdrant_client import QdrantClient

    database = QdrantClient(":memory:")
    monkeypatch.setattr(rag, "qdrant_client_from_settings", lambda: database)
    monkeypatch.setenv("RAG_MIN_SCORE", "0.5")
    assert rag.setup(client=database) == 13
    assert pipeline.query("¿Cuánto cuesta un programa de formación de 8 semanas?") == "Respuesta ficticia del modelo."
    asked = [request["path"] for request in server.requests]
    assert asked == ["/v1/embeddings"] * 14 + ["/v1/chat/completions"]  # 13 chunks, the question, the answer
    sent_to_writer = server.requests[-1]["body"]["messages"][1]["content"]
    assert "<fragmento" in sent_to_writer and "PREGUNTA:\n¿Cuánto cuesta un programa de formación de 8 semanas?" in sent_to_writer
    assert pipeline.main(["¿Pregunta ficticia?"]) == 0 and capsys.readouterr().out == "Respuesta ficticia del modelo.\n"


# ---------------------------------------------------------------- the request limit of the service (HTTP 429)


def limited(server, monkeypatch, path="/v1/embeddings", retry_after="7", recovers=True):
    """The server refuses ``path`` for the limit; the wait is not slept: it is noted, and after it the server answers again (if ``recovers``)."""
    good = server.answers[path]
    server.answers[path] = (429, {"error": "limit"}, {} if retry_after is None else {"Retry-After": retry_after})
    waits = []

    def sleep(seconds):
        waits.append(seconds)
        if recovers:
            server.answers[path] = good

    monkeypatch.setattr(rag.time, "sleep", sleep)
    return waits


@pytest.mark.parametrize("retry_after, waited", [("7", 7), (None, 60), ("soon", 60), ("3600", rag.MAX_LIMIT_WAIT_SECONDS), ("0", 1), ("nan", 60)])
def test_the_batch_work_waits_what_the_service_asks_and_tries_again(server, monkeypatch, capsys, retry_after, waited):
    waits = limited(server, monkeypatch, retry_after=retry_after)
    assert rag.patiently(rag.embed, "texto") == [0.25, -0.5, 1.0]
    assert waits == [waited] and "request limit" in capsys.readouterr().err


def test_it_gives_up_if_the_limit_does_not_go_away(server, monkeypatch):
    waits = limited(server, monkeypatch, recovers=False)
    with pytest.raises(rag.ModelApiError, match="HTTP 429"):
        rag.patiently(rag.embed, "texto")
    assert len(waits) == rag.LIMIT_ATTEMPTS - 1 and len(server.requests) == rag.LIMIT_ATTEMPTS


def test_another_refusal_is_not_tried_again(server, monkeypatch):
    waits = limited(server, monkeypatch)
    server.answers["/v1/embeddings"] = (401, {"error": "no"}, {})
    with pytest.raises(rag.ModelApiError, match="HTTP 401"):
        rag.patiently(rag.embed, "texto")
    assert waits == [] and len(server.requests) == 1


def test_setup_survives_the_limit(server, monkeypatch):
    from qdrant_client import QdrantClient

    waits = limited(server, monkeypatch)
    assert rag.setup(client=QdrantClient(":memory:")) == 13
    assert waits == [7]


def test_the_terminal_waits_but_query_for_the_api_does_not(server, monkeypatch, capsys):
    from qdrant_client import QdrantClient

    database = QdrantClient(":memory:")
    monkeypatch.setattr(rag, "qdrant_client_from_settings", lambda: database)
    monkeypatch.setenv("RAG_MIN_SCORE", "0.5")
    rag.setup(client=database)
    waits = limited(server, monkeypatch, path="/v1/chat/completions")
    with pytest.raises(rag.ModelApiError, match="HTTP 429"):  # query() is what the API calls: it fails at once
        pipeline.query("¿Pregunta ficticia?")
    assert waits == []
    server.answers["/v1/chat/completions"] = (429, {"error": "limit"}, {"Retry-After": "7"})
    assert pipeline.main(["¿Pregunta ficticia?"]) == 0
    assert waits == [7] and capsys.readouterr().out == "Respuesta ficticia del modelo.\n"

