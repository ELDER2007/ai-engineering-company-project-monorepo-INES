"""Unit tests of a department worker (data/pipelines/rfp_intake/agents.py), with a scripted model: no request is spent.

The worker of `soporte` stands for the three: they share the code, and only the department changes.

Run them from the repository root:    uv run pytest tests/pipelines/test_rfp_intake_worker.py
"""

import json

from data.pipelines.rfp_intake import agents

DOCUMENT = "NubeSoft, Miami. We think we need 12 support agents covering us 24/7. We also like football."
EXTRACT = "We think we need 12 support agents covering us 24/7."
METADATA = agents.Metadata(client_name="NubeSoft", client_hq="Miami")


def run(answer: dict, extracts=(EXTRACT,)):
    calls = []

    def model(system: str, message: str) -> str:
        calls.append((system, message))
        return json.dumps(answer)

    assignment = agents.Assignment(department_id="soporte", extracts=list(extracts))
    return agents.analyse_department(model, DOCUMENT, METADATA, assignment), calls


ANSWER = {
    "summary": "Soporte 24/7 con 12 agentes.",
    "tasks": ["Proponer turnos para cubrir 24/7"],
    "figures": [{"what": "Agentes", "value": "12", "quote": EXTRACT}],
    "open_questions": ["¿Qué idiomas?"],
}


def test_it_keeps_what_the_document_supports():
    aspects, _ = run(ANSWER)
    assert aspects.summary == ANSWER["summary"] and aspects.tasks == ANSWER["tasks"]
    assert [(figure.what, figure.value) for figure in aspects.figures] == [("Agentes", "12")]
    assert aspects.open_questions == ["¿Qué idiomas?"]


def test_it_gets_the_shared_facts_and_only_the_extracts_of_its_department():
    _, [(system, message)] = run(ANSWER)
    assert "Customer Support (outsourcing)" in system and "SLA" in system
    assert "NubeSoft" in message and EXTRACT in message
    assert "football" not in message


def test_with_no_verified_extract_it_reads_the_whole_document():
    _, [(_, message)] = run(ANSWER, extracts=())
    assert "football" in message


def test_an_invented_headcount_never_gets_through():
    invented = {
        "summary": "Hacen falta 30 agentes.",
        "tasks": ["Contratar 30 agentes"],
        "figures": [{"what": "Agentes", "value": "30", "quote": EXTRACT}],
        "open_questions": [],
    }
    aspects, _ = run(invented)
    assert aspects.figures == [] and aspects.tasks == []
    assert "30" not in aspects.summary
    assert any("Agentes" in question for question in aspects.open_questions)


def test_a_missing_volume_becomes_an_open_question():
    aspects, _ = run({"summary": "Soporte.", "tasks": [], "figures": [], "open_questions": []})
    assert any("no da cifras de volumen" in question for question in aspects.open_questions)
