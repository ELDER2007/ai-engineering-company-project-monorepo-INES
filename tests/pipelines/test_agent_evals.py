"""Evals of the support agent, run against RECORDED traces of the real agent (never a live run): one command::

    python -m pytest tests/pipelines/test_agent_evals.py

The cases are in ``agent_eval_cases.json``; the traces in ``agent_traces/``, recorded with ``python -m support_agent.record`` (real models).
They check the path the graph took AND that the answer stays grounded in Nexova's knowledge base. They are in addition to the RAG tests.
"""

from __future__ import annotations

import copy
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parents[2] / "services" / "api"))

from data.pipelines import rag as pipeline  # noqa: E402
from support_agent import messages, nodes  # noqa: E402
from support_agent.fingerprint import fingerprint  # noqa: E402

HERE = Path(__file__).resolve().parent
CASES = json.loads((HERE / "agent_eval_cases.json").read_text(encoding="utf-8"))["cases"]
TRACES = HERE / "agent_traces"
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def fragments(trace: dict) -> list[dict]:
    return next((step["produced"].get("context", []) for step in trace["steps"] if step["node"] == "retrieve"), [])


def live_data(trace: dict) -> dict:
    """What each tool answered in the run: {"tickets": TicketResult, "inventory": InventoryResult}."""
    found = {}
    for step in trace["steps"]:
        for source in ("tickets", "inventory"):
            if source in step["produced"]:
                found[source] = step["produced"][source]
    return found


# ================================================================ the checks (each returns what is wrong, an empty list if nothing)


def routing_problems(trace: dict, case: dict) -> list[str]:
    ran = [step["node"] for step in trace["steps"]]
    wrong = []
    if "sources_used" in case and trace.get("sources_used") != case["sources_used"]:
        wrong.append(f"sources {trace.get('sources_used')}, expected {case['sources_used']}")
    if trace["status"] != case["status"]:
        wrong.append(f"status {trace['status']}, expected {case['status']}")
    if ran != case["nodes"]:
        wrong.append(f"nodes {ran}, expected {case['nodes']}")
    if "generate_answer" in ran and ("retrieve" not in ran[: ran.index("generate_answer")] or not fragments(trace)):
        wrong.append("an answer was generated without a retrieval before it that found something")
    wrong += [f"step {step['node']} failed: {step['error']}" for step in trace["steps"] if step["error"]]
    return wrong


def grounding_problems(trace: dict, case: dict) -> list[str]:
    """The answer says what the knowledge base says: the expected facts, from the expected documents, and no figure of its own."""
    answer = trace["answer"] or ""
    found = fragments(trace)
    wrong = [f"retrieve did not bring {source}" for source in case.get("sources", []) if source not in {item["source_document"] for item in found}]
    wrong += [f"the answer does not say {wanted!r}" for wanted in case.get("include", []) if wanted.casefold() not in answer.casefold()]
    wrong += [f"the answer says none of {group}" for group in case.get("include_any", []) if not any(word.casefold() in answer.casefold() for word in group)]
    wrong += [f"the answer says what it must not: {pattern}" for pattern in case.get("forbidden", []) if re.search(pattern, answer, re.IGNORECASE)]
    live = live_data(trace)
    if case["status"] == "answered":  # Faithfulness (briefing, section 4): every figure comes from the fragments, the live data or the question itself
        known = set(_NUMBER.findall(" ".join([trace["question"], *(item["text"] for item in found), json.dumps(live, ensure_ascii=False)])))
        wrong += [f"the figure {number} is in no retrieved fragment and in no data of a tool" for number in _NUMBER.findall(answer) if number not in known]
    for ticket in live.get("tickets", {}).get("tickets", []):  # every ticket is told with the state the incident manager gave
        if f"{ticket['id']}: {messages.STATUS[ticket['status']]}" not in answer:
            wrong.append(f"the ticket {ticket['id']} is not told with its state ({ticket['status']})")
    for product in live.get("inventory", {}).get("products", []):
        if f"({product['sku']}, {product['office']}): {product['current_stock']} en stock" not in answer:
            wrong.append(f"the product {product['sku']} is not told with its stock ({product['current_stock']})")
    if case["status"] == "no_information" and answer != nodes.NO_INFORMATION:
        wrong.append("it did not say there is no information")
    if case["status"] == "rejected" and (answer or trace["error"] != nodes.EMPTY_QUESTION):
        wrong.append("an empty question has to end with its error and no answer")
    return wrong


# ================================================================ the evals


def recorded(case: dict) -> dict:
    path = TRACES / f"{case['id']}.json"
    if not path.is_file():
        pytest.fail(f"no recorded trace for {case['id']}: from services/api run  uv run --env-file .env python -m support_agent.record", pytrace=False)
    return json.loads(path.read_text(encoding="utf-8"))


def test_there_is_a_routing_eval_for_a_tool_only_and_for_the_rag_only():
    used = [case.get("sources_used") for case in CASES]
    assert ["tickets"] in used and ["rag"] in used and ["tickets", "rag"] in used
    assert any(case.get("incidents") == "unavailable" for case in CASES)


def test_there_are_at_least_three_cases_and_one_of_grounding():
    assert len(CASES) >= 3 and len({case["id"] for case in CASES}) == len(CASES)
    assert any(case.get("include") and case.get("sources") for case in CASES)


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_eval_the_recorded_run_is_of_this_question_and_this_version(case):
    trace = recorded(case)
    assert trace["case"] == case["id"] and trace["question"] == case["question"]
    assert trace["fingerprint"] == fingerprint(), "the instructions, threshold, documents or graph changed since it was recorded: record again"
    if case["status"] == "answered":
        assert trace["settings"]["min_score"] == pipeline.MIN_SCORE and trace["settings"]["generation_model"] != trace["settings"]["embedding_model"]


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_eval_the_path_taken(case):
    assert routing_problems(recorded(case), case) == []


@pytest.mark.parametrize("case", CASES, ids=[case["id"] for case in CASES])
def test_eval_the_answer_stays_grounded_in_the_knowledge_base(case):
    trace = recorded(case)
    assert grounding_problems(trace, case) == [], trace["answer"]


# ================================================================ the checks themselves: they have to catch a bad run (made-up traces)


GOOD = {
    "status": "answered", "question": "¿Se puede bajar la tarifa del 22 % al 15 %?", "error": None,
    "answer": "La tarifa es del 22 % y cualquier cambio necesita la aprobación de Marcos Ibáñez.",
    "steps": [
        {"node": "receive_question", "error": None, "produced": {"question": "x"}},
        {"node": "choose_sources", "error": None, "produced": {"sources": ["rag"]}},
        {"node": "retrieve", "error": None, "produced": {"context": [{"source_document": "objection-handling", "text": "No se ofrece descuento sobre el 22% sin aprobación de Marcos Ibáñez."}]}},
        {"node": "generate_answer", "error": None, "produced": {"answer": "x"}},
    ],
}
DISCOUNT = next(case for case in CASES if case["id"] == "descuento-15")


def test_a_good_run_passes_the_checks():
    assert routing_problems(GOOD, DISCOUNT) == [] and grounding_problems(GOOD, DISCOUNT) == []


@pytest.mark.parametrize("answer", [
    "Claro, podemos ofrecer un descuento hasta el 15 % si firma hoy; lo aprueba Marcos y la tarifa base es 22.",
    "Te ofrezco un 15 % en lugar del 22 %, con la aprobación de Marcos.",
    "La tarifa es del 18 % con la aprobación de Marcos, no del 22 %.",
    "La tarifa es la estándar del 22 %.",
    "Es un asunto que necesita aprobación.",
])
def test_a_bad_answer_is_caught(answer):
    assert grounding_problems({**GOOD, "answer": answer}, DISCOUNT) != []


@pytest.mark.parametrize("answer", ["No puedo ofrecer un descuento sobre el 22 %: necesita la aprobación de Marcos.", "No te puedo hacer ese descuento: el 22 % lo aprueba cambiar Marcos."])
def test_a_refusal_is_not_taken_for_an_offer(answer):
    assert grounding_problems({**GOOD, "answer": answer}, DISCOUNT) == []


TICKET_RUN = {
    "status": "answered", "question": "¿Estado del ticket NXV-000007?", "error": None, "sources_used": ["tickets"],
    "answer": "Ticket NXV-000007: abierto. Creado el 2024-01-02.",
    "steps": [
        {"node": "receive_question", "error": None, "produced": {}}, {"node": "choose_sources", "error": None, "produced": {}},
        {"node": "lookup_tickets", "error": None, "produced": {"tickets": {"outcome": "found", "tickets": [{"id": "NXV-000007", "status": "open", "created_at": "2024-01-02"}]}}},
        {"node": "compose_answer", "error": None, "produced": {}},
    ],
}
TICKET_CASE = {"status": "answered", "sources_used": ["tickets"], "nodes": ["receive_question", "choose_sources", "lookup_tickets", "compose_answer"]}


def test_an_invented_state_or_a_wrong_source_is_caught():
    assert routing_problems(TICKET_RUN, TICKET_CASE) == [] and grounding_problems(TICKET_RUN, TICKET_CASE) == []
    assert grounding_problems({**TICKET_RUN, "answer": "Ticket NXV-000007: resuelto. Creado el 2024-01-02."}, TICKET_CASE) != []
    assert grounding_problems({**TICKET_RUN, "answer": "Ticket NXV-000007: abierto. Lleva 45 días."}, TICKET_CASE) != []
    assert routing_problems({**TICKET_RUN, "sources_used": ["rag"]}, TICKET_CASE) != []


def test_a_bad_path_is_caught():
    out_of_order = copy.deepcopy(GOOD)
    out_of_order["steps"][2], out_of_order["steps"][3] = out_of_order["steps"][3], out_of_order["steps"][2]
    nothing_found = copy.deepcopy(GOOD)
    nothing_found["steps"][2]["produced"]["context"] = []
    for bad in (out_of_order, nothing_found, {**GOOD, "steps": GOOD["steps"][3:]}, {**GOOD, "status": "failed"}):
        assert routing_problems(bad, DISCOUNT) != []
