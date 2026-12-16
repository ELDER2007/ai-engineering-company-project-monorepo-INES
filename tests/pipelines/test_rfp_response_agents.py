"""Unit tests of a writer and of the evaluators of part 2 (data/pipelines/rfp_intake/), with a scripted model: no request is spent.

Each department has its own writer (writers/); the three share how the model is asked. Each file of tests has its failing case:
a draft that the evaluation rejects. The loop around them (limit, persistence, HTTP) is tested in services/api/tests/test_rfp_response.py.

Run them from the repository root:    uv run pytest tests/pipelines/test_rfp_response_agents.py
"""

import json

import pytest

from data.pipelines.rfp_intake import agents, drafting, evaluation
from data.pipelines.rfp_intake.handoff import Handoff, Workstream
from data.pipelines.rfp_intake.writers import WRITERS, SelectionWriter, SupportWriter, TrainingWriter

ASPECTS = agents.KeyAspects(
    summary="Buscar 5 mandos medios.",
    tasks=["Definir los 5 perfiles"],
    figures=[agents.Figure(what="Posiciones", value="5", quote="Executive search for 5 mid-management positions.")],
    open_questions=["¿Plazo de cierre?"],
)
HANDOFF = Handoff(
    ticket_id="t-1",
    rfp_id="RFP-1",
    currency="EUR",
    metadata=agents.Metadata(client_name="Vantex Retail Group", client_hq="España", deadline="August 18, 2026"),
    overview="Vantex pide una búsqueda de 5 mandos medios.",
    sales_requests=[],
    workstreams=[
        Workstream(department_id="seleccion", department_name="Talent Selection Operations", owner="Javier Almeida", extracts=[], key_aspects=ASPECTS)
    ],
)
CONTEXT = drafting.context_for(HANDOFF, "seleccion")

# A draft that follows the briefing (section 5) for an executive search of a client in España.
DRAFT_OK = (
    "## Búsqueda ejecutiva\nBuscaremos 5 mandos medios para Vantex Retail Group.\n- Definiremos los 5 perfiles con su equipo.\n"
    "- El cierre será de 15 días hábiles como mínimo.\n- Las horas de consultoría se confirmarán con el cliente.\n- El precio se cotiza en EUR y se confirmará con Javier Almeida.\n"
    "Incluimos la garantía de satisfacción de 90 días."
)
# The same draft, promising what the guidelines forbid: a closing time under 15 business days (and a price in dollars).
DRAFT_BROKEN = DRAFT_OK.replace("El cierre será de 15 días hábiles como mínimo", "Cerraremos la búsqueda en 10 días hábiles").replace("EUR", "USD")


def model_saying(answer: dict):
    calls = []

    def model(system: str, message: str) -> str:
        calls.append((system, message))
        return json.dumps(answer, ensure_ascii=False)

    model.calls = calls
    return model


# ================================================================ the writer


def test_the_writer_gets_the_handoff_of_part_1_and_the_rules_of_its_department():
    model = model_saying({"content": DRAFT_OK})

    assert drafting.write_section(model, CONTEXT) == DRAFT_OK

    [(system, message)] = model.calls
    assert "Talent Selection Operations" in system and "garantía de satisfacción de 90 días" in system
    assert "15 business days" in system and "EUR" in system  # the rules of an executive search in España
    assert "SLA" not in system  # a rule of another department
    assert "Posiciones" in message and "Vantex Retail Group" in message  # what part 1 found, never the PDF


def test_each_department_has_its_own_writer_with_its_own_data_and_rules():
    support = Handoff(
        ticket_id="t-2",
        rfp_id="RFP-2",
        currency="USD",
        metadata=agents.Metadata(client_name="NubeSoft", client_hq="Miami"),
        overview="NubeSoft pide soporte 24/7.",
        sales_requests=[],
        workstreams=[
            Workstream(
                department_id="soporte",
                department_name="Customer Support (outsourcing)",
                owner="Roberto Díaz",
                extracts=[],
                key_aspects=agents.KeyAspects(summary="Soporte 24/7 con 12 agentes.", tasks=["Proponer turnos"], figures=[], open_questions=[]),
            )
        ],
    )
    model = model_saying({"content": "Soporte."})

    drafting.write_section(model, drafting.context_for(support, "soporte"))

    [(system, message)] = model.calls
    assert "Customer Support (outsourcing)" in system and "SLA de respuesta de 24 horas" in system and "USD" in system
    assert "15 business days" not in system and "Talent Selection" not in system  # nothing of the selection writer
    assert "NubeSoft" in message and "Vantex" not in message


def test_the_three_writers_are_separate_agents_with_their_own_instructions():
    assert {department: type(writer) for department, writer in WRITERS.items()} == {
        "seleccion": SelectionWriter,
        "capacitacion": TrainingWriter,
        "soporte": SupportWriter,
    }
    assert [writer.name for writer in WRITERS.values()] == ["writer_seleccion", "writer_capacitacion", "writer_soporte"]
    for department, writer in WRITERS.items():
        instructions = writer.instructions("EUR")
        assert writer.focus in instructions
        assert not any(other.focus in instructions for key, other in WRITERS.items() if key != department)


def test_a_writer_does_not_write_the_section_of_another_department():
    model = model_saying({"content": DRAFT_OK})
    with pytest.raises(ValueError):
        SupportWriter().write(model, CONTEXT)
    assert model.calls == []


def test_a_rejected_draft_goes_back_to_its_writer_with_the_feedback():
    model = model_saying({"content": DRAFT_OK})

    drafting.write_section(model, CONTEXT, previous=DRAFT_BROKEN, feedback=["[cierre-minimo-15-dias-habiles] Sube el cierre a 15 días hábiles."])

    [(_, message)] = model.calls
    assert DRAFT_BROKEN in message and "Sube el cierre a 15 días hábiles." in message


def test_a_writer_that_answers_nothing_usable_is_an_error():
    with pytest.raises(agents.ModelError):
        drafting.write_section(model_saying({"text": "wrong field"}), CONTEXT)


# ================================================================ the evaluators: compliance (company guidelines)


def test_a_draft_that_follows_the_guidelines_complies():
    result = evaluation.evaluate_compliance(model_saying({}), DRAFT_OK, "seleccion", "EUR", "Vantex Retail Group")
    assert result.passed and result.issues == []


def test_preferences_are_not_references_so_no_request_is_spent_on_them():
    model = model_saying({})
    assert evaluation.evaluate_compliance(model, DRAFT_OK + "\nSe acordará según sus preferencias.", "seleccion", "EUR", None).passed
    assert model.calls == []


def test_a_draft_that_promises_what_the_guidelines_forbid_fails_compliance():
    """Section 5 of the briefing: an executive search never commits to less than 15 business days."""
    result = evaluation.evaluate_compliance(model_saying({}), DRAFT_BROKEN, "seleccion", "EUR", "Vantex Retail Group")

    assert result.passed is False
    assert "cierre-minimo-15-dias-habiles" in {issue.rule for issue in result.issues}
    assert "moneda-segun-sede" in {issue.rule for issue in result.issues}  # and the dollars of a client in España


def test_a_failed_compliance_makes_the_whole_evaluation_fail_and_tells_the_writer_what_to_fix():
    compliance = evaluation.evaluate_compliance(model_saying({}), DRAFT_BROKEN, "seleccion", "EUR", "Vantex Retail Group")
    others = [evaluation.CriterionResult(criterion="readability", passed=True), evaluation.CriterionResult(criterion="relevance", passed=True)]

    result = evaluation.combine("seleccion", 1, [*others, compliance])

    assert (result.compliance.passed, result.overall_pass) == (False, False)
    assert result.readability.passed and result.relevance.passed
    assert "10 días hábiles" in result.feedback_for_generator and "15" in result.feedback_for_generator  # concrete and actionable
    assert [violation.rule for violation in result.compliance.violations] == [issue.rule for issue in compliance.issues]


# ================================================================ the evaluators: relevance


def test_a_draft_that_answers_the_rfp_is_relevant():
    model = model_saying({"covers_what_the_rfp_asks": True, "covered": ["5 perfiles"], "missing_aspects": [], "problems": []})
    assert evaluation.evaluate_relevance(model, DRAFT_OK, CONTEXT, "seleccion").passed


def test_a_draft_with_a_figure_the_rfp_never_gave_fails_relevance_even_if_the_model_agrees():
    model = model_saying({"covers_what_the_rfp_asks": True, "covered": [], "missing_aspects": [], "problems": []})

    result = evaluation.evaluate_relevance(model, DRAFT_OK + "\nCubriremos 12 vacantes por 4500 EUR.", CONTEXT, "seleccion")

    assert result.passed is False
    assert [issue.rule for issue in result.issues] == ["pertinencia-cifras-inventadas"]


@pytest.mark.parametrize(
    "claim",
    [
        "Hemos trabajado con clientes del sector retail en proyectos similares.",  # written by the real model
        "Contamos con amplia experiencia en este sector.",
        "Nuestra experiencia nos avala.",
    ],
)
def test_experience_nobody_stated_is_never_accepted(claim):
    model = model_saying({"covers_what_the_rfp_asks": True, "covered": [], "missing_aspects": [], "problems": []})

    result = evaluation.evaluate_relevance(model, DRAFT_OK + "\n" + claim, CONTEXT, "seleccion")

    assert [issue.rule for issue in result.issues] == ["pertinencia-experiencia-inventada"]


def test_talking_about_the_experience_of_others_is_not_a_claim():
    model = model_saying({"covers_what_the_rfp_asks": True, "covered": [], "missing_aspects": [], "problems": []})
    text = DRAFT_OK + "\nCuidaremos la experiencia de sus clientes. Trabajamos con su equipo. Pediremos experiencia en retail a cada perfil."
    assert evaluation.evaluate_relevance(model, text, CONTEXT, "seleccion").passed


def test_a_draft_that_leaves_out_what_the_client_asked_fails_relevance():
    model = model_saying({"covers_what_the_rfp_asks": False, "covered": [], "missing_aspects": ["Los perfiles"], "problems": []})
    draft = DRAFT_OK.replace("5 mandos medios", "algunos mandos medios").replace("los 5 perfiles", "los perfiles")

    result = evaluation.evaluate_relevance(model, draft, CONTEXT, "seleccion")

    assert result.passed is False and "Posiciones: 5" in result.missing_aspects and "Los perfiles" in result.missing_aspects


# ================================================================ the evaluators: readability (needs the library of the API environment)


def test_a_draft_of_very_long_sentences_fails_readability():
    pytest.importorskip("readability")
    long = "Nuestro equipo de consultores llevará a cabo un proceso completo que incluye la definición de los perfiles, la identificación de candidatos, las entrevistas y la presentación de una terna final con todos los informes necesarios para decidir con total garantía. "
    result = evaluation.evaluate_readability(long * 3)
    assert result.passed is False and "legibilidad-frases" in {issue.rule for issue in result.issues}
    clear = DRAFT_OK + " Cada paso se explica con frases cortas y claras. Los perfiles exactos se confirmarán con el cliente. Mantendremos informado a su equipo."
    assert evaluation.evaluate_readability(clear).passed
