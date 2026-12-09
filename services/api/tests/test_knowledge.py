"""``POST /knowledge/query`` (RAG): the session it needs, what it accepts, what it answers and what it never shows.

The models of 4Geeks are not wired yet, so a made-up writer and made-up vectors stand in for them; Qdrant runs in memory.
"""

from __future__ import annotations

import ast
import logging
from pathlib import Path

import pytest
from conftest import BOB, headers_for
from fastapi.testclient import TestClient
from qdrant_client import QdrantClient
from qdrant_client.http.exceptions import ResponseHandlingException

from core.errors import INTERNAL_ERROR_MESSAGE, UNAVAILABLE_MESSAGE
from data.pipelines import rag as pipeline
from data.process import rag as indexing
from knowledge import router as knowledge_router
from main import app

URL = "/knowledge/query"
ANSWER = "Respuesta redactada ficticia.\nFuente: pricing-model — Sección ficticia"


@pytest.fixture
def client(users_db) -> TestClient:
    return TestClient(app)  # not used as a context manager: the startup of the app is not what is tested here


@pytest.fixture
def asked(monkeypatch) -> list:
    """Stands in for ``query()`` and records the questions the router passes to it."""
    questions = []
    monkeypatch.setattr(knowledge_router, "query", lambda question: questions.append(question) or ANSWER)
    return questions


def signed_in() -> dict[str, str]:
    return headers_for(BOB)  # a signed-in user who is not an administrator


def ask(client: TestClient, body, headers=None):
    return client.post(URL, json=body, headers=signed_in() if headers is None else headers)


# ---------------------------------------------------------------- the contract


def test_it_answers_only_the_text_of_the_model(client, asked):
    response = ask(client, {"question": "  ¿Cuánto cuesta lo ficticio?  "})
    assert response.status_code == 200 and response.json() == {"answer": ANSWER}
    assert asked == ["¿Cuánto cuesta lo ficticio?"]  # query() once, with the question


@pytest.mark.parametrize("headers", [{}, {"Authorization": "Bearer not-a-token"}])
def test_without_a_valid_session_nothing_is_asked(client, asked, headers):
    response = ask(client, {"question": "pregunta ficticia"}, headers=headers)
    assert response.status_code == 401 and asked == []


@pytest.mark.parametrize("body", [
    {}, {"question": ""}, {"question": "   \n "}, {"question": None}, {"question": 7}, {"question": ["a"]}, {"question": "x" * 2001},
    {"question": "ficticia", "k": 50}, {"question": "ficticia", "min_score": 0}, {"pregunta": "ficticia"}, ["ficticia"],
])
def test_a_body_that_is_not_just_a_question_is_a_422_and_nothing_is_asked(client, asked, body):
    response = ask(client, body)
    assert response.status_code == 422 and asked == []
    assert all(set(error) <= {"type", "loc", "msg"} for error in response.json()["detail"])  # what was sent is never echoed


def test_a_question_of_the_longest_length_is_accepted(client, asked):
    assert ask(client, {"question": "x" * 2000}).status_code == 200


def test_the_published_contract_is_one_post_with_a_question_and_an_answer():
    schema = app.openapi()
    assert [path for path in schema["paths"] if path.startswith("/knowledge")] == [URL] and list(schema["paths"][URL]) == ["post"]
    models = schema["components"]["schemas"]
    assert set(models["KnowledgeQuestion"]["properties"]) == {"question"} and models["KnowledgeQuestion"]["additionalProperties"] is False
    assert set(models["KnowledgeAnswer"]["properties"]) == {"answer"} and models["KnowledgeQuestion"]["required"] == ["question"]


def test_the_router_calls_query_and_holds_no_search_or_generation_of_its_own():
    tree = ast.parse(Path(knowledge_router.__file__).read_text(encoding="utf-8"))
    imported = {(node.module, alias.name) for node in ast.walk(tree) if isinstance(node, ast.ImportFrom) for alias in node.names}
    assert {name for module, name in imported if module.startswith("data.")} == {"KnowledgeBaseError", "query"}
    assert ("data.pipelines.rag", "query") in imported
    used = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)} | {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
    assert not used & {"retrieve", "generate_answer", "embed", "query_points", "QdrantClient", "build_prompt"}
    assert not any(isinstance(node, ast.Import) and any("qdrant" in alias.name for alias in node.names) for node in ast.walk(tree))


# ---------------------------------------------------------------- when it cannot answer


@pytest.mark.parametrize("problem", [
    pipeline.KnowledgeBaseError("the collection nexova_knowledge does not exist"),
    pipeline.GenerationNotAvailable("the call to the generation model 'secret-model-id' is not written yet"),
    indexing.EmbeddingNotAvailable("EMBEDDING_MODEL_ID is not set"),
])
def test_when_the_knowledge_base_cannot_answer_it_is_a_503_that_tells_nothing_internal(client, monkeypatch, caplog, problem):
    def fail(question):
        raise problem

    monkeypatch.setattr(knowledge_router, "query", fail)
    with caplog.at_level(logging.ERROR):
        response = ask(client, {"question": "pregunta ficticia"})
    assert response.status_code == 503 and response.json() == {"detail": UNAVAILABLE_MESSAGE}
    assert str(problem) in caplog.text  # the reason is in the server log


def test_an_unexpected_failure_is_a_generic_500(client, monkeypatch):
    def fail(question):
        raise RuntimeError("http://user:very-secret@models.example.test failed, with the fragment 'texto interno'")

    monkeypatch.setattr(knowledge_router, "query", fail)
    response = ask(client, {"question": "pregunta ficticia"})
    assert response.status_code == 500 and response.json()["detail"] == INTERNAL_ERROR_MESSAGE
    assert "secret" not in response.text and "interno" not in response.text


def test_as_the_project_is_today_it_answers_503_and_not_a_made_up_answer(client, monkeypatch):
    """No threshold chosen and no model wired: the real query() stops."""
    for name in ("RAG_MIN_SCORE", "EMBEDDING_MODEL_ID", "GENERATION_MODEL_ID"):
        monkeypatch.delenv(name, raising=False)
    response = ask(client, {"question": "¿Cuánto cuesta un programa ficticio?"})
    assert response.status_code == 503 and response.json() == {"detail": UNAVAILABLE_MESSAGE}


def test_with_qdrant_down_it_is_a_503_and_the_address_stays_inside(client, monkeypatch, caplog):
    class Down:
        def collection_exists(self, name):
            raise ResponseHandlingException(ConnectionError("cannot reach http://user:very-secret@qdrant.internal:6333"))

    monkeypatch.setenv("RAG_MIN_SCORE", "0.5")
    monkeypatch.setattr(indexing, "qdrant_client_from_settings", Down)
    with caplog.at_level(logging.INFO):
        response = ask(client, {"question": "pregunta ficticia"})
    assert response.status_code == 503 and response.json() == {"detail": UNAVAILABLE_MESSAGE}
    assert "ResponseHandlingException" in caplog.text and "very-secret" not in caplog.text


# ---------------------------------------------------------------- the whole way, and what never leaves the server


def test_the_client_gets_no_fragment_and_no_score_which_stay_in_the_server_log(client, monkeypatch, caplog):
    database = QdrantClient(":memory:")
    chunks = [indexing.Chunk("pricing-model", "Sección ficticia", number, f"CONTENIDO INTERNO DEL FRAGMENTO {number}") for number in range(3)]
    indexing.store_chunks(database, chunks, [[1.0, 0.0], [0.8, 0.6], [0.0, 1.0]])
    monkeypatch.setattr(indexing, "qdrant_client_from_settings", lambda: database)
    monkeypatch.setattr(indexing, "embed", lambda text: [1.0, 0.0])
    monkeypatch.setattr(pipeline, "_request_completion", lambda system, message, model: ANSWER)
    monkeypatch.setenv("GENERATION_MODEL_ID", "fictitious-generation-model")
    monkeypatch.delenv("EMBEDDING_MODEL_ID", raising=False)
    monkeypatch.setenv("RAG_MIN_SCORE", "0.5")
    with caplog.at_level(logging.INFO, logger="data.pipelines.rag"):
        response = ask(client, {"question": "Soy un prospecto llamado Nombre Privado: ¿cuánto cuesta?"})
    assert response.status_code == 200 and response.json() == {"answer": ANSWER}
    for hidden in ("CONTENIDO INTERNO", "0.800", "1.000", "score", "chunk_index"):
        assert hidden not in response.text, hidden
    # for debugging and to trace the source: which fragments, with their scores, the dropped one too; never the question
    assert "pricing-model#0 1.000" in caplog.text and "pricing-model#1 0.800" in caplog.text and "pricing-model#2 0.000 dropped" in caplog.text
    assert "found=3 kept=2" in caplog.text and "Nombre Privado" not in caplog.text and "CONTENIDO INTERNO" not in caplog.text
