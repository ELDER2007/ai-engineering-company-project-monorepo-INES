"""The evaluation of the search (``data/pipelines/rag_eval.py``): the test set it demands and how Recall@3 is counted.

**Every document and question here is made up** ("ficticio"). The real test set (``data/eval/test-queries.json``) has to be written from the four documents
of Nexova; the Recall@3 of the knowledge base is NOT measured by these tests.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

import pytest

from data.pipelines import rag as pipeline
from data.pipelines import rag_eval
from data.process import rag

REPO = Path(__file__).resolve().parents[2]
TOPICS = {"service-lines": "servicios", "pricing-model": "tarifas", "hiring-process-sla": "plazos", "objection-handling": "objeciones"}


@pytest.fixture(autouse=True)
def nothing_real(monkeypatch):
    monkeypatch.setattr(rag, "qdrant_client_from_settings", lambda: pytest.fail("a unit test tried to use a real Qdrant"))
    for name in ("RAG_MIN_SCORE", "EMBEDDING_MODEL_ID", "GENERATION_MODEL_ID"):
        monkeypatch.delenv(name, raising=False)


def sentence(source: str, number: int) -> str:
    return f"Frase ficticia número {number} sobre {TOPICS[source]}."


@pytest.fixture
def folder(tmp_path) -> Path:
    for source, topic in TOPICS.items():
        text = "# Documento ficticio\n\n" + "".join(f"## Apartado {n} de {topic}\n\n{sentence(source, n)}\n\n" for n in range(1, 4))
        (tmp_path / rag.file_name(source)).write_text(text, encoding="utf-8")
    return tmp_path


def good_queries() -> list[dict]:
    """Eight made-up questions: two for each document; the two of objections are marked as such."""
    return [{"id": f"q{index:02d}", "question": f"Pregunta ficticia {index} sobre {TOPICS[source]}", "source_document": source,
             "expected_text": sentence(source, number), "objection": source == "objection-handling"}
            for index, (source, number) in enumerate(((source, number) for source in TOPICS for number in (1, 2)), start=1)]


def write(tmp_path: Path, content) -> Path:
    path = tmp_path / "test-queries.json"
    path.write_text(content if isinstance(content, str) else json.dumps(content, ensure_ascii=False), encoding="utf-8")
    return path


# ---------------------------------------------------------------- what the statement asks of the test set


def test_the_requirements_are_the_ones_of_the_briefing():
    briefing = " ".join((REPO / "Nexova-RAG.md").read_text(encoding="utf-8").split())
    assert "**Recall@3**: al menos el 80%" in briefing and (rag_eval.TOP_K, rag_eval.TARGET_PERCENT) == (3, 80)
    assert "`data/eval/test-queries.json` con al menos 8 preguntas" in briefing and rag_eval.MIN_QUERIES == 8
    assert "al menos dos objeciones de venta reales tomadas de `nexova-objection-handling.es.md`" in briefing and rag_eval.MIN_OBJECTIONS == 2
    assert rag_eval.TEST_QUERIES == REPO / "data" / "eval" / "test-queries.json"
    assert rag_eval.OBJECTIONS_DOCUMENT in rag.SOURCE_DOCUMENTS


def test_a_set_that_meets_everything_is_accepted(tmp_path, folder):
    queries = rag_eval.load_queries(write(tmp_path, {"queries": good_queries()}))
    assert len(queries) == 8
    rag_eval.check_against_documents(queries, rag.prepare_chunks(folder))


def drop(queries, source):
    return [q if q["source_document"] != source else {**q, "source_document": "pricing-model", "objection": False} for q in queries]


def change(queries, **new):
    return [{**queries[0], **new}, *queries[1:]]


@pytest.mark.parametrize("broken, message", [
    (lambda q: q[:7], "7 questions and at least 8"),
    (lambda q: drop(q, "hiring-process-sla"), "no question covers: hiring-process-sla"),
    (lambda q: [{**x, "objection": False} for x in q], "0 questions are marked as sales objections"),
    (lambda q: [*q[:-1], {**q[-1], "objection": False}], "1 questions are marked as sales objections"),
    (lambda q: change(q, objection=True), "a sales objection comes from objection-handling"),
    (lambda q: change(q, source_document="discounts"), "unknown source_document"),
    (lambda q: change(q, question="  "), "missing question"),
    (lambda q: change(q, expected_text="22 %"), "shorter than 20 characters"),
    (lambda q: change(q, objection="yes"), "objection has to be true or false"),
    (lambda q: change(q, id=q[1]["id"]), "same id"),
    (lambda q: change(q, question=q[1]["question"].upper()), "same question"),
])
def test_a_set_that_does_not_meet_a_requirement_is_refused_and_told_why(tmp_path, broken, message):
    with pytest.raises(rag.KnowledgeBaseError, match=message):
        rag_eval.load_queries(write(tmp_path, {"queries": broken(good_queries())}))


@pytest.mark.parametrize("content, message", [("{not json", "not valid JSON"), ([1], '"queries"'), ({"preguntas": []}, '"queries"'), ({"queries": ["x"]}, '"queries"')])
def test_a_file_with_another_shape_is_refused(tmp_path, content, message):
    with pytest.raises(rag.KnowledgeBaseError, match=message):
        rag_eval.load_queries(write(tmp_path, content))


def test_a_sentence_that_is_not_in_its_document_is_refused(folder):
    queries = change(good_queries(), expected_text="Una frase que no está en ningún documento ficticio.")
    with pytest.raises(rag.KnowledgeBaseError, match="q01: its expected_text is in no chunk"):
        rag_eval.check_against_documents(queries, rag.prepare_chunks(folder))
    queries = change(good_queries(), expected_text=sentence("pricing-model", 1))  # it exists, but in another document
    with pytest.raises(rag.KnowledgeBaseError, match="in no chunk of service-lines"):
        rag_eval.check_against_documents(queries, rag.prepare_chunks(folder))


def test_a_sentence_found_in_several_sections_does_not_name_a_correct_chunk(folder):
    with pytest.raises(rag.KnowledgeBaseError, match="in 3 sections"):
        rag_eval.check_against_documents(change(good_queries(), expected_text="Frase ficticia número"), rag.prepare_chunks(folder))


def test_line_breaks_capitals_and_emphasis_do_not_matter(folder):
    queries = change(good_queries(), expected_text="FRASE ficticia   número 1\nsobre **servicios**.")
    rag_eval.check_against_documents(queries, rag.prepare_chunks(folder))


# ---------------------------------------------------------------- how Recall@3 is counted


def chunks_by_sentence(folder: Path) -> dict:
    return {sentence(chunk.source_document, int(re.search(r"número (\d)", chunk.text).group(1))): chunk.payload for chunk in rag.prepare_chunks(folder)}


def searcher(folder: Path, places: list[int | None]):
    """A made-up search: for question number i it puts the correct chunk at ``places[i]`` (1, 2, 3, 4...) or nowhere (None)."""
    found, queries = chunks_by_sentence(folder), good_queries()

    def search(question: str) -> list[dict]:
        index = next(i for i, q in enumerate(queries) if q["question"] == question)
        correct = found[queries[index]["expected_text"]]
        others = [payload for payload in found.values() if payload != correct][:5]
        if places[index] is not None:
            others.insert(places[index] - 1, correct)
        return others

    return search


@pytest.mark.parametrize("places, hits, passed", [
    ([1] * 8, 8, True),
    ([1, 2, 3, 1, 2, 3, 1, None], 7, True),          # 87.5 %
    ([1, 1, 1, 1, 1, 1, None, None], 6, False),      # 75 %: not enough
    ([3] * 8, 8, True),                              # third is still among the first three
    ([4] * 8, 0, False),                             # fourth does not count, even if the search answers more than three
    ([None] * 8, 0, False),
])
def test_only_the_first_three_results_count(folder, places, hits, passed):
    report = rag_eval.evaluate(good_queries(), searcher(folder, places))
    assert (report["hits"], report["passed"], report["recall_percent"]) == (hits, passed, 100 * hits / 8)
    assert [item["rank"] for item in report["results"]] == [place if place and place <= 3 else None for place in places]
    assert all(len(item["found"]) <= 3 for item in report["results"])


def test_exactly_eighty_percent_reaches_the_target(folder):
    queries = (good_queries() + [{**q, "id": f"x{q['id']}", "question": q["question"] + " bis"} for q in good_queries()])[:10]
    found = chunks_by_sentence(folder)
    misses = {queries[0]["question"], queries[1]["question"]}
    report = rag_eval.evaluate(queries, lambda asked: [] if asked in misses else [found[next(q for q in queries if q["question"] == asked)["expected_text"]]])
    assert report["hits"] == 8 and report["recall_percent"] == 80 and report["passed"]


def test_the_right_sentence_in_another_document_is_not_the_correct_chunk(folder):
    query = good_queries()[0]
    impostor = {**chunks_by_sentence(folder)[query["expected_text"]], "source_document": "pricing-model"}
    assert rag_eval.evaluate([query], lambda question: [impostor])["hits"] == 0


# ---------------------------------------------------------------- the measurement and the command


@pytest.fixture
def real_search(monkeypatch, folder):
    """Replaces only ``retrieve()``: it records how it is asked and finds the correct chunk first."""
    asked, found, queries = [], chunks_by_sentence(folder), good_queries()

    def retrieve(question, *, k=5, min_score):
        asked.append((k, min_score))
        return [found[next(q for q in queries if q["question"] == question)["expected_text"]]] if min_score <= 0.5 else []

    monkeypatch.setattr(pipeline, "retrieve", retrieve)
    return asked


def test_it_measures_with_retrieve_asking_for_three_and_without_a_threshold(tmp_path, folder, real_search, monkeypatch):
    monkeypatch.setattr(pipeline, "MIN_SCORE", None)  # no threshold anywhere: only the figure of the statement is measured
    report = rag_eval.measure(write(tmp_path, {"queries": good_queries()}), folder)
    assert report["hits"] == 8 and report["with_threshold"] is None
    assert real_search == [(3, -1.0)] * 8


def test_with_the_threshold_of_the_code_it_measures_a_second_time(tmp_path, folder, real_search):
    report = rag_eval.measure(write(tmp_path, {"queries": good_queries()}), folder)
    assert report["with_threshold"]["min_score"] == pipeline.MIN_SCORE
    assert real_search == [(3, -1.0)] * 8 + [(3, pipeline.MIN_SCORE)] * 8


def test_the_whole_chain_setup_retrieve_and_measure_works_together(tmp_path, folder, monkeypatch):
    """Nothing of the search is replaced: setup() indexes the made-up documents in Qdrant in memory and the REAL retrieve() is measured. Only the embedding
    model is made up: it points each text to its topic and number, and gets two questions wrong on purpose."""
    from qdrant_client import QdrantClient

    def made_up_vector(text, model):
        topic = next(index for index, word in enumerate(TOPICS.values()) if word in text)
        number = int(re.search(r"(?:número|ficticia) (\d)", text).group(1)) if not text.startswith("Pregunta") else int(good_queries()[int(text.split()[2]) - 1]["expected_text"].split()[3])
        if text.startswith(("Pregunta ficticia 1 ", "Pregunta ficticia 2 ")):
            topic = (topic + 1) % len(TOPICS)  # these two look in the wrong document
        vector = [0.01] * 12
        vector[topic * 3 + number - 1] = 1.0
        return vector

    database = QdrantClient(":memory:")
    monkeypatch.setenv("EMBEDDING_MODEL_ID", "fictitious-embedding-model")
    monkeypatch.setattr(rag, "_request_embedding", made_up_vector)
    monkeypatch.setattr(rag, "qdrant_client_from_settings", lambda: database)
    assert rag.setup(folder, client=database) == 12

    report = rag_eval.measure(write(tmp_path, {"queries": good_queries()}), folder)

    assert [item["rank"] for item in report["results"][2:]] == [1] * 6  # the right chunk, first
    assert report["results"][0]["found"][0].startswith("pricing-model#")  # the first one went to another document
    assert report["hits"] == 6 and report["recall_percent"] == 75 and not report["passed"]


def test_with_a_threshold_set_it_also_says_what_gets_through_it(tmp_path, folder, real_search, monkeypatch):
    monkeypatch.setenv("RAG_MIN_SCORE", "0.9")
    report = rag_eval.measure(write(tmp_path, {"queries": good_queries()}), folder)
    assert report["passed"] and report["with_threshold"] == {"min_score": 0.9, "hits": 0, "recall_percent": 0.0, "passed": False}
    assert "0 of 8" in rag_eval.describe(report)


def test_the_command_says_reached_or_not_and_writes_the_figures(tmp_path, folder, real_search, capsys):
    queries = write(tmp_path, {"queries": good_queries()})
    output = tmp_path / "report.json"
    assert rag_eval.main(["--queries", str(queries), "--folder", str(folder), "--output", str(output)]) == 0
    printed = capsys.readouterr().out
    assert "8 of 8 = 100.0 %" in printed and "REACHED" in printed and "place 1" in printed
    assert json.loads(output.read_text(encoding="utf-8"))["recall_percent"] == 100


def test_the_command_fails_when_the_target_is_not_reached(tmp_path, folder, monkeypatch, capsys):
    monkeypatch.setattr(pipeline, "retrieve", lambda question, **options: [])
    assert rag_eval.main(["--queries", str(write(tmp_path, {"queries": good_queries()})), "--folder", str(folder)]) == 1
    assert "NOT REACHED" in capsys.readouterr().out


@pytest.mark.parametrize("what, message", [("no test set", "does not exist"), ("no documents", "missing source documents")])
def test_when_it_cannot_be_measured_it_says_so_with_code_2_and_gives_no_figure(tmp_path, folder, capsys, what, message):
    queries = tmp_path / "nothing.json" if what == "no test set" else write(tmp_path, {"queries": good_queries()})
    documents = folder if what == "no test set" else tmp_path / "empty"
    assert rag_eval.main(["--queries", str(queries), "--folder", str(documents)]) == 2
    out = capsys.readouterr()
    assert message in out.err and "Recall" not in out.out


def test_a_test_set_that_is_not_utf8_is_refused_with_a_clear_message(tmp_path):
    path = tmp_path / "test-queries.json"
    path.write_bytes('{"queries": "número"}'.encode("latin-1"))
    with pytest.raises(rag.KnowledgeBaseError, match="is not UTF-8"):
        rag_eval.load_queries(path)


def test_the_figures_can_be_written_into_a_folder_that_does_not_exist_yet(tmp_path, folder, real_search):
    output = tmp_path / "carpeta" / "nueva" / "report.json"
    assert rag_eval.main(["--queries", str(write(tmp_path, {"queries": good_queries()})), "--folder", str(folder), "--output", str(output)]) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["hits"] == 8


def test_if_the_figures_cannot_be_written_it_says_so_with_code_2(tmp_path, folder, real_search, capsys):
    (tmp_path / "ocupado").write_text("es un archivo, no una carpeta", encoding="utf-8")
    queries = str(write(tmp_path, {"queries": good_queries()}))
    assert rag_eval.main(["--queries", queries, "--folder", str(folder), "--output", str(tmp_path / "ocupado" / "r.json")]) == 2
    assert "could not be written" in capsys.readouterr().err

