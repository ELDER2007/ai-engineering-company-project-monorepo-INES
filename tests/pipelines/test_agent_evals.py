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
from support_agent import nodes  # noqa: E402
from support_agent.fingerprint import fingerprint  # noqa: E402

HERE = Path(__file__).resolve().parent
CASES = json.loads((HERE / "agent_eval_cases.json").read_text(encoding="utf-8"))["cases"]
TRACES = HERE / "agent_traces"
_NUMBER = re.compile(r"\d+(?:[.,]\d+)*")


def fragments(trace: dict) -> list[dict]:
    return next((step["produced"].get("context", []) for step in trace["steps"] if step["node"] == "retrieve"), [])


# ================================================================ the checks (each returns what is wrong, an empty list if nothing)


def routing_problems(trace: dict, case: dict) -> list[str]:
    ran = [step["node"] for step in trace["steps"]]
    wrong = []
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
    if case["status"] == "answered":  # Faithfulness (briefing, section 4): every figure comes from the fragments or from the question itself
        known = set(_NUMBER.findall(" ".join([trace["question"], *(item["text"] for item in found)])))
        wrong += [f"the figure {number} is in no retrieved fragment" for number in _NUMBER.findall(answer) if number not in known]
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


def test_a_bad_path_is_caught():
    out_of_order = copy.deepcopy(GOOD)
    out_of_order["steps"][1], out_of_order["steps"][2] = out_of_order["steps"][2], out_of_order["steps"][1]
    nothing_found = copy.deepcopy(GOOD)
    nothing_found["steps"][1]["produced"]["context"] = []
    for bad in (out_of_order, nothing_found, {**GOOD, "steps": GOOD["steps"][2:]}, {**GOOD, "status": "failed"}):
        assert routing_problems(bad, DISCOUNT) != []
