"""Company guidelines of a proposal (section 5 of the briefing), as checkable rules: data/pipelines/rfp_intake/guidelines.py.

No model and no third-party library: the same draft always gets the same verdict. Run from the repository root:

    uv run pytest tests/pipelines/test_rfp_guidelines.py
"""

import pytest

from data.pipelines.rfp_intake import guidelines

SELECCION_OK = """## Búsqueda ejecutiva de mandos medios
Buscaremos 5 mandos medios para Vantex Retail Group.
- Definiremos los 5 perfiles junto con su equipo.
- Presentaremos candidatos con un cierre de 15 días hábiles.
- El precio se cotiza en EUR y se confirmará con Javier Almeida.
Incluimos la garantía de satisfacción de 90 días. Cada paso se explica con frases cortas para que la propuesta se lea sin esfuerzo."""

CAPACITACION_OK = """## Programa de liderazgo
Formaremos a 40 participantes en liderazgo.
- Diseñaremos el programa con Elena Vargas.
- La modalidad y la duración están por confirmar con el cliente.
- El precio se cotiza en EUR.
Incluimos la garantía de satisfacción de 90 días. Las frases son cortas y el lenguaje es sencillo para que cualquier persona lo entienda."""


def rules(text: str, department: str, currency: str | None = "EUR") -> set[str]:
    return {violation.rule for violation in guidelines.check(text, department, currency)}


def test_a_section_that_follows_every_rule_has_no_violation():
    assert rules(SELECCION_OK, "seleccion") == set()
    assert rules(CAPACITACION_OK, "capacitacion") == set()
    soporte = "Soporte 24/7. El SLA de respuesta de 24 horas se cumple. Garantía de satisfacción de 90 días. Precio en USD."
    assert rules(soporte, "soporte", "USD") == set()


def test_the_90_day_guarantee_is_required_in_every_section():
    without = SELECCION_OK.replace("garantía de satisfacción de 90 días", "garantía de calidad")
    assert rules(without, "seleccion") == {"garantia-90-dias"}
    assert rules(CAPACITACION_OK.replace("90", "30"), "capacitacion") == {"garantia-90-dias"}


@pytest.mark.parametrize(
    "added",
    [
        "Si no cumple sus expectativas, puede cancelar el servicio sin costo adicional.",  # written by the real model
        "Si el servicio no cumple sus expectativas, lo ajustamos sin costo adicional.",  # written by the real model
        "Le devolvemos el importe.",
    ],
)
def test_no_condition_can_be_invented_for_the_guarantee(added):
    text = SELECCION_OK.replace("garantía de satisfacción de 90 días.", f"garantía de satisfacción de 90 días. {added}")
    assert rules(text, "seleccion") == {"garantia-90-dias"}
    assert rules(SELECCION_OK + "\nEl diagnóstico inicial se hace sin coste.", "seleccion") == set()  # not about the guarantee


def test_the_price_is_quoted_in_the_currency_of_the_headquarters():
    assert rules(SELECCION_OK.replace("EUR", "USD"), "seleccion") == {"moneda-segun-sede"}
    assert rules(SELECCION_OK.replace("EUR", "$"), "seleccion") == {"moneda-segun-sede"}
    assert rules(SELECCION_OK.replace("El precio se cotiza en EUR y", "El precio"), "seleccion") == {"moneda-segun-sede"}
    miami = SELECCION_OK.replace("EUR", "USD")
    assert rules(miami, "seleccion", "USD") == set()
    assert rules(SELECCION_OK, "seleccion", "USD") == {"moneda-segun-sede"}


def test_without_a_headquarters_the_currency_cannot_be_known_and_a_rewrite_cannot_fix_it():
    [violation] = guidelines.check(SELECCION_OK, "seleccion", None)
    assert violation.rule == "moneda-segun-sede" and violation.fixable is False


@pytest.mark.parametrize(
    "closing, broken",
    [
        ("15 días hábiles", False),
        ("20 días hábiles", False),
        ("entre 15 y 20 días hábiles", False),
        ("3 semanas", False),
        ("14 días hábiles", True),
        ("10 días hábiles", True),
        ("entre 10 y 15 días hábiles", True),
        ("2 semanas", True),
        ("20 días", True),  # plain days cannot be compared with a rule in business days
    ],
)
def test_an_executive_search_never_commits_to_less_than_15_business_days(closing, broken):
    text = SELECCION_OK.replace("un cierre de 15 días hábiles", f"un cierre en {closing}")
    assert (rules(text, "seleccion") == {"cierre-minimo-15-dias-habiles"}) is broken


def test_a_search_that_commits_to_no_closing_time_breaks_nothing():
    text = SELECCION_OK.replace("Presentaremos candidatos con un cierre de 15 días hábiles.", "Presentaremos candidatos.")
    assert rules(text, "seleccion") == set()  # the rule forbids a short commitment, it does not demand one


def test_the_time_of_an_intermediate_deliverable_is_not_the_closing_time():
    text = SELECCION_OK.replace("Presentaremos candidatos con un cierre de 15 días hábiles.", "El primer informe de shortlist llega en 2 semanas. El cierre total se definirá con el responsable.")
    assert rules(text, "seleccion") == set()
    assert rules(SELECCION_OK.replace("un cierre de 15 días hábiles", "un cierre en 2 semanas"), "seleccion") == {"cierre-minimo-15-dias-habiles"}
    assert rules(CAPACITACION_OK.replace("Formaremos", "Cerraremos en 2 semanas y formaremos"), "capacitacion") == set()  # the rule is only for the search


def test_an_outsourced_support_section_has_to_state_the_24_hour_sla():
    base = "Soporte con agentes. Garantía de satisfacción de 90 días. Precio en EUR. "
    assert rules(base, "soporte") == {"sla-24-horas"}
    assert rules(base + "El SLA de respuesta de 24 horas es nuestro compromiso.", "soporte") == set()
    assert rules(base + "Respuesta en 24 h garantizada.", "soporte") == set()
    assert rules(base + "SLA de respuesta de 48 horas.", "soporte") == {"sla-24-horas"}


def test_the_writer_is_told_the_rules_that_apply_to_its_department():
    assert any("15 business days" in rule for rule in guidelines.rules_for("seleccion", "EUR"))
    assert not any("15 business days" in rule for rule in guidelines.rules_for("capacitacion", "EUR"))
    assert any("24 hours" in rule for rule in guidelines.rules_for("soporte", "USD"))
    assert any("USD" in rule for rule in guidelines.rules_for("soporte", "USD"))
