"""The optional LLM classifier that chooses the sources of the support agent. The model is always replaced: no request leaves the machine."""

from __future__ import annotations

import json
import sys
import time
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parents[2] / "services" / "api"))

from data.pipelines import rag as pipeline  # noqa: E402
from data.process import rag as knowledge  # noqa: E402
from support_agent import llm_router, routing, routing_eval, trace  # noqa: E402
from support_agent.tools import inventory  # noqa: E402
from support_agent.tools.contracts import InventoryResult, Product  # noqa: E402


@pytest.fixture(autouse=True)
def throw_away(tmp_path, monkeypatch):
    for name in ("DATABASE_URL", "TELEMETRY_DATABASE_URL", "REPORTING_DATABASE_URL", "LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.setenv(name, "")
    monkeypatch.delenv("AGENT_ROUTER", raising=False)
    monkeypatch.setenv("GENERATION_MODEL_ID", "test/chat")
    monkeypatch.setenv("EMBEDDING_MODEL_ID", "test/embed")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENT_TRACE_DIR", str(tmp_path / "traces"))


@pytest.fixture
def model(monkeypatch):
    """A model that answers what the test tells it to, and remembers what it was sent."""

    class Fake:
        answer: object = {"sources": ["rag"]}
        sent: list = []

        def __call__(self, system, message, model_id):
            self.sent.append((system, message, model_id))
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer if isinstance(self.answer, str) else json.dumps(self.answer)

    fake = Fake()
    fake.sent = []
    monkeypatch.setattr(pipeline, "_request_completion", fake)
    return fake


@pytest.fixture
def on(monkeypatch):
    monkeypatch.setenv("AGENT_ROUTER", "llm")


# ---------------------------------------------------------------- off unless it is turned on


@pytest.mark.parametrize("setting", [None, "", "rules", "something else"])
def test_without_the_setting_the_rules_decide_and_no_model_is_asked(model, monkeypatch, setting):
    if setting is not None:
        monkeypatch.setenv("AGENT_ROUTER", setting)
    question = "¿Hay stock de portátiles en Miami?"
    assert llm_router.plan(question) == routing.plan(question)
    assert model.sent == []


# ---------------------------------------------------------------- what the model decides


def test_a_reworded_stock_question_the_rules_miss_goes_to_the_inventory(model, on):
    question = "¿Andamos cortos de ratones?"
    assert routing.plan(question)[0] == ["rag"]  # the fragility
    model.answer = {"sources": ["inventory"], "products": ["ratón"]}
    assert llm_router.plan(question) == (["inventory"], {"inventory": {"terms": ["ratón"], "office": None}}, ["clasificador LLM: inventory"])


def test_a_reworded_ticket_question_carries_its_filters(model, on):
    model.answer = {"sources": ["tickets"], "statuses": ["open", "in_progress"], "categories": ["TECHNICAL"], "search": True}
    sources, requests, _ = llm_router.plan("¿Cuántas averías técnicas nos quedan por arreglar?")
    assert sources == ["tickets"]
    assert requests == {"tickets": {"statuses": ["open", "in_progress"], "categories": ["TECHNICAL"], "search": True}}


def test_a_word_that_fools_the_rules_does_not_fool_the_decision(model, on):
    question = "¿Cuántas unidades de negocio tiene Nexova?"
    assert routing.plan(question)[0] == ["inventory"]  # the fragility, the other way round
    assert llm_router.plan(question) == (["rag"], {}, ["clasificador LLM: rag"])


def test_several_sources_come_out_in_the_order_of_the_graph_and_once_each(model, on):
    model.answer = {"sources": ["rag", "inventory", "tickets", "rag"], "search": True}
    assert llm_router.plan("de todo un poco")[0] == ["tickets", "inventory", "rag"]


def test_the_question_goes_as_the_message_and_to_the_generation_model(model, on):
    llm_router.plan("¿Qué servicios tenéis?")
    assert model.sent == [(llm_router.INSTRUCTIONS, "¿Qué servicios tenéis?", "test/chat")]


def test_json_inside_a_code_block_is_read(model, on):
    model.answer = '```json\n{"sources": ["inventory"], "office": "Miami"}\n```'
    assert llm_router.plan("¿Nos sobra algo en Miami?")[1] == {"inventory": {"terms": [], "office": "Miami"}}


# ---------------------------------------------------------------- what it is not trusted with


def test_the_ticket_number_is_the_one_in_the_question(model, on):
    model.answer = {"sources": ["tickets"]}
    assert llm_router.plan("¿Cómo va el NXV-000054?")[1] == {"tickets": {"ticket_ids": ["NXV-000054"]}}


def test_a_ticket_number_is_looked_up_even_if_the_model_forgets_the_tool(model, on):
    model.answer = {"sources": ["rag"]}
    assert llm_router.plan("¿Cómo va el NXV-000054 y qué garantía damos?")[0] == ["tickets", "rag"]


def test_asking_for_a_change_is_still_noticed(model, on):
    model.answer = {"sources": ["tickets"]}
    _, requests, reasons = llm_router.plan("Cierra el ticket NXV-000054")
    assert requests["change_requested"] is True and "pide un cambio: las herramientas solo consultan" in reasons


# ---------------------------------------------------------------- the rules are behind it


@pytest.mark.parametrize("answer", [
    knowledge.ModelApiError("the model API answered HTTP 429"), RuntimeError("anything"), "no sé", "{broken", "",
    {"sources": []}, {"sources": ["internet"]}, {"sources": ["tickets"], "statuses": ["deleted"]},
    {"sources": ["inventory"], "office": "Narnia"}, {"sources": ["rag"], "ticket_ids": ["NXV-999999"]}, {"products": ["ratón"]},
], ids=["rate-limit", "crash", "prose", "broken-json", "empty", "no-sources", "unknown-source", "unknown-status", "unknown-office", "invented-field", "missing-sources"])
def test_if_the_model_fails_or_answers_something_else_the_rules_decide(model, on, answer):
    model.answer = answer
    question = "¿Hay stock de portátiles en Miami?"
    sources, requests, reasons = llm_router.plan(question)
    ruled = routing.plan(question)
    assert (sources, requests) == ruled[:2]
    assert reasons == [*ruled[2], "el clasificador LLM no respondió: han decidido las reglas"]


def test_a_model_that_hangs_is_not_waited_for(monkeypatch, on):
    monkeypatch.setattr(llm_router, "CLASSIFIER_TIMEOUT_SECONDS", 0.05)
    monkeypatch.setattr(pipeline, "_request_completion", lambda *arguments: time.sleep(1.0))
    started = time.perf_counter()
    sources, _, reasons = llm_router.plan("¿Hay stock de portátiles?")
    assert time.perf_counter() - started < 0.8
    assert sources == ["inventory"] and reasons[-1] == "el clasificador LLM no respondió: han decidido las reglas"


# ---------------------------------------------------------------- through the graph


def test_the_graph_takes_the_path_the_classifier_chose_and_the_trace_says_why(model, on, monkeypatch):
    asked = []

    def stock(query, timeout=5.0):
        asked.append(query.model_dump())
        return InventoryResult(outcome="found", products=[Product(name="Ratón de pruebas", sku="NXV-IT-901", office="Valencia", current_stock=1, minimum_stock=5)])

    monkeypatch.setattr(inventory, "lookup_stock", stock)
    model.answer = {"sources": ["inventory"], "products": ["ratón"]}
    result = trace.run_agent("¿Andamos cortos de ratones?")
    assert [step["node"] for step in result["steps"]] == ["receive_question", "choose_sources", "lookup_inventory", "compose_answer"]
    assert result["steps"][1]["produced"]["reasons"] == ["clasificador LLM: inventory"]
    assert asked == [{"terms": ["ratón"], "office": None}]
    assert "Ratón de pruebas" in result["answer"]


# ---------------------------------------------------------------- the comparison


def test_the_comparison_counts_a_question_right_only_with_exactly_its_sources():
    cases = [{"kind": "a", "question": "1", "sources": ["rag"]}, {"kind": "a", "question": "2", "sources": ["tickets", "rag"]}, {"kind": "b", "question": "3", "sources": ["inventory"]}]
    answers = {"1": ["rag"], "2": ["tickets"], "3": ["inventory"]}
    report = routing_eval.measure(cases, answers.__getitem__)
    assert report == {"hits": 2, "total": 3, "kinds": {"a": [1, 2], "b": [1, 1]}, "wrong": [{"question": "2", "expected": ["tickets", "rag"], "got": ["tickets"]}]}


def test_the_figures_of_the_rules_given_in_the_readme():
    cases = json.loads(routing_eval.CASES.read_text(encoding="utf-8"))["cases"]
    report = routing_eval.measure(cases, lambda question: routing.plan(question)[0])
    assert (report["hits"], report["total"]) == (13, 30)
    assert report["kinds"] == {"direct": [6, 6], "reworded": [4, 16], "trap": [0, 3], "mixed": [3, 5]}
