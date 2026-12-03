"""The four REAL documents of Nexova (``docs/company-knowledge-base/``): untouched, and cut so that no rule is separated from what it conditions.

What each chunk must hold was decided by READING the documents: every service, price block, objection and rule of the SLA is one chunk, and the
sentences that condition a figure travel with it.
"""

from __future__ import annotations

import re
import subprocess

import pytest

from data.pipelines import rag_eval
from data.process import rag

COPIED_FROM = "4GeeksAcademy/ai-engineering-syllabus, content/contexts/00-general-contexts/nexova/, commit 5e8b3d79a736"
ORIGINAL = {  # the git blob hash of each original file: it changes if a single character changes
    "nexova-hiring-process-sla.es.md": "513da147e14ddc33e30280f989e694c969bf8be8",
    "nexova-objection-handling.es.md": "ca8e50f0b9d9642ea9ad3b4112f46e98cdad449f",
    "nexova-pricing-model.es.md": "b879219f6b65c2a668b95390106966feed7d8c58",
    "nexova-service-lines.es.md": "dc8ec46fc7e2d98fcdbaee262d948d9302086a56",
}


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


@pytest.fixture(scope="module")
def chunks():
    return rag.prepare_chunks()


def of(chunks, source: str) -> list[rag.Chunk]:
    return [chunk for chunk in chunks if chunk.source_document == source]


def only(chunks, source: str, words: str) -> str:
    """The text of the ONE chunk of ``source`` that says ``words``."""
    found = [flat(chunk.text) for chunk in of(chunks, source) if words in flat(chunk.text)]
    assert len(found) == 1, (source, words, len(found))
    return found[0]


@pytest.mark.parametrize("name", sorted(ORIGINAL))
def test_each_document_is_the_one_of_the_course_without_a_single_change(name):
    path = rag.KNOWLEDGE_BASE / name
    found = subprocess.run(["git", "hash-object", "--no-filters", str(path)], capture_output=True, text=True, check=True).stdout.strip()
    assert found == ORIGINAL[name]


def test_the_four_files_are_the_ones_the_briefing_names():
    assert sorted(ORIGINAL) == sorted(rag.file_name(source) for source in rag.SOURCE_DOCUMENTS)


@pytest.mark.parametrize("source, sections", [
    ("service-lines", ["Headhunting ejecutivo y de mandos medios", "Outsourcing de equipos de soporte al cliente", "Formación corporativa en habilidades blandas y liderazgo"]),
    ("pricing-model", ["Headhunting ejecutivo", "Outsourcing de soporte al cliente", "Formación corporativa"]),
    ("hiring-process-sla", ["Tiempos de entrega comprometidos por tipo de búsqueda", "SLA del Proceso de Contratación", "SLA del Proceso de Contratación"]),
    ("objection-handling", ["22% me parece caro comparado con otras firmas.", "¿Puedo pagar todo al final, cuando el candidato empiece a trabajar?",
                            "¿Qué pasa si no estoy conforme con la terna presentada?", "¿Trabajan con empresas de mi mismo sector que sean competencia directa?"]),
])
def test_every_document_gives_its_natural_units_named_by_what_they_are_about(chunks, source, sections):
    assert [chunk.section for chunk in of(chunks, source)] == sections
    assert len(sections) >= rag.MIN_CHUNKS_PER_DOCUMENT


@pytest.mark.parametrize("source", rag.SOURCE_DOCUMENTS)
def test_no_line_of_a_document_is_lost_or_changed(chunks, source):
    written = [line for line in (rag.KNOWLEDGE_BASE / rag.file_name(source)).read_text(encoding="utf-8-sig").split("\n") if line.strip() and not line.startswith("# ")]
    kept = [line for chunk in of(chunks, source) for line in chunk.text.split("\n")]
    assert all(line.rstrip() in kept for line in written), [line for line in written if line.rstrip() not in kept]
    assert all(line in [w.rstrip() for w in written] for line in kept if line.strip() and " > " not in line and not line.startswith(("Líneas de Servicio", "Modelo de Tarifas", "SLA del Proceso", "Manejo de Objeciones")))


def test_every_service_line_carries_the_opening_sentence_and_the_rule_that_applies_to_all(chunks):
    for chunk in of(chunks, "service-lines"):
        text = flat(chunk.text)
        assert "Nexova opera tres líneas de negocio:" in text and "Cada línea de servicio se contrata de forma independiente; un cliente puede contratar una, dos o las tres." in text
    assert "Tamaño mínimo de equipo contratable: 5 agentes." in only(chunks, "service-lines", "agentes de soporte")
    assert "6 a 8 semanas" in only(chunks, "service-lines", "búsqueda y selección de perfiles gerenciales")


def test_each_block_of_prices_keeps_its_label_its_figures_and_its_conditions(chunks):
    headhunting = only(chunks, "pricing-model", "22% del salario anual bruto")
    for words in ("Headhunting ejecutivo:", "30% al iniciar la búsqueda, 30% al presentar la terna final, 40% al momento de la contratación",
                  "antes de 6 meses por causas atribuibles al proceso de selección"):
        assert words in headhunting, words
    outsourcing = only(chunks, "pricing-model", "entre 1.800 y 2.400 USD")
    assert "penalidad equivalente a un mes de tarifa" in outsourcing and "Contrato mínimo: 6 meses" in outsourcing
    training = only(chunks, "pricing-model", "desde 6.200 USD")
    for words in ("Formación corporativa:", "3.500 USD", "8.900 USD", "hasta 15 personas", "Grupos de más de 15 personas requieren cotización personalizada"):
        assert words in training, words


def test_the_delivery_times_never_travel_without_saying_they_are_averages_not_a_guarantee(chunks):
    times = only(chunks, "hiring-process-sla", "8 semanas promedio, terna de 3 candidatos")
    assert "6 semanas promedio" in times and "5 semanas promedio" in times
    assert "Estos tiempos son promedios basados en búsquedas anteriores exitosas, no una garantía contractual estricta, salvo que el contrato lo especifique explícitamente." in times
    assert "Javier Almeida" in only(chunks, "hiring-process-sla", "Si a las 4 semanas")
    assert "ubicación geográfica muy restrictivos" in only(chunks, "hiring-process-sla", "Nexova no garantiza tiempos de entrega")


@pytest.mark.parametrize("question, condition", [
    ("22% me parece caro", "No se debe ofrecer un descuento sobre el 22% sin aprobación de Marcos Ibáñez."),
    ("¿Puedo pagar todo al final", "Solo clientes con más de 2 años de relación comercial pueden solicitar un esquema alternativo, y debe aprobarlo Finanzas."),
    ("terna presentada", "siempre que el cliente haya dado feedback específico"),
    ("competencia directa", "Esto se debe comunicar con transparencia, nunca ocultarlo."),
])
def test_each_objection_stays_with_its_whole_answer_and_its_condition(chunks, question, condition):
    assert condition in only(chunks, "objection-handling", question)


# ---------------------------------------------------------------- the real test set of Recall@3 (data/eval/test-queries.json)


def test_the_real_test_set_meets_every_requirement_and_each_sentence_names_one_chunk(chunks):
    queries = rag_eval.load_queries()
    rag_eval.check_against_documents(queries, chunks)
    assert len(queries) >= 8 and {query["source_document"] for query in queries} == set(rag.SOURCE_DOCUMENTS)
    for query in queries:  # exactly one chunk of the real documents is the right one
        right = [chunk for chunk in chunks if rag_eval._is_correct(chunk.payload, query)]
        assert len(right) == 1, (query["id"], len(right))


def test_the_objections_of_the_test_set_are_the_ones_of_the_document(chunks):
    """"Real" objections: those marked as such point to the four of the document, and three keep their words."""
    objections = [query for query in rag_eval.load_queries() if query["objection"]]
    answered_by = {next(chunk.chunk_index for chunk in chunks if rag_eval._is_correct(chunk.payload, query)) for query in objections}
    assert len(objections) >= 2 and answered_by == {0, 1, 2, 3}
    document = (rag.KNOWLEDGE_BASE / rag.file_name("objection-handling")).read_text(encoding="utf-8")
    assert sum(f'"{query["question"]}"' in document for query in objections) == 3


def test_the_two_example_questions_of_the_briefing_are_in_the_test_set():
    briefing = flat((rag.KNOWLEDGE_BASE.parents[1] / "Nexova-RAG.md").read_text(encoding="utf-8")).casefold()
    asked = {query["question"].casefold() for query in rag_eval.load_queries()}
    for example in ("¿cuánto cuesta un programa de formación de 8 semanas?", "¿qué pasa si la terna no me convence?"):
        assert example in briefing and example in asked, example


def test_no_question_copies_the_sentence_it_has_to_find():
    for query in rag_eval.load_queries():
        assert query["expected_text"].casefold() not in query["question"].casefold(), query["id"]

