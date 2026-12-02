"""The design document (``docs/rag/rag-design.md`` and ``.es.md``) says what the code does, and says what is missing while it is missing.

If the code changes, or something pending gets done, these tests fail until the document is updated.
"""

from __future__ import annotations

import inspect
import re
from pathlib import Path

import pytest

from data.pipelines import rag as pipeline
from data.pipelines import rag_eval
from data.process import rag

REPO = Path(__file__).resolve().parents[2]
FOLDER = REPO / "docs" / "rag"
DOCS = {"en": FOLDER / "rag-design.md", "es": FOLDER / "rag-design.es.md"}
PENDING = {"en": "Pending", "es": "Pendiente"}


@pytest.fixture(params=sorted(DOCS))
def doc(request):
    return request.param, DOCS[request.param].read_text(encoding="utf-8")


def headings(text: str) -> list[tuple[int, str]]:
    """``(line number, title)`` of every heading from level 2 down. A "##" inside a code block (the worked example has one) is not a heading."""
    inside, out = False, []
    for number, line in enumerate(text.splitlines()):
        if line.startswith("```"):
            inside = not inside
        elif not inside and line.startswith("##"):
            out.append((number, line))
    return out


def section(text: str, number: int) -> str:
    top = [(at, title) for at, title in headings(text) if not title.startswith("###")]
    start = next(index for index, (_, title) in enumerate(top) if title.startswith(f"## {number}. "))
    end = top[start + 1][0] if start + 1 < len(top) else len(text.splitlines())
    return "\n".join(text.splitlines()[top[start][0]:end]) + "\n"


def size_table(language: str, chunking: str) -> list[list[str]]:
    """The rows, one for each document, of the table of the "size and chunks per document" part (the chunking section has another table by document)."""
    part = chunking.split({"en": "### Size and chunks per document", "es": "### Tamaño y fragmentos por documento"}[language])[1].split("\n###")[0]
    return [row for row in rows(part) if row[0].strip("`") in rag.SOURCE_DOCUMENTS]


def rows(text: str) -> list[list[str]]:
    return [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in text.splitlines() if line.startswith("|")]


def test_both_languages_exist_link_each_other_and_have_the_same_sections():
    english, spanish = (DOCS[language].read_text(encoding="utf-8") for language in ("en", "es"))
    assert "(./rag-design.es.md)" in english and "(./rag-design.md)" in spanish
    assert [title.split(" ")[0] for _, title in headings(english)] == [title.split(" ")[0] for _, title in headings(spanish)]


def test_every_relative_link_exists(doc):
    _, text = doc
    links = re.findall(r"\]\((\.[^)#]+)\)", text)
    assert links and all((FOLDER / link).resolve().exists() for link in links), [link for link in links if not (FOLDER / link).resolve().exists()]


# ---------------------------------------------------------------- the process, end to end


def test_the_diagram_and_the_numbered_flow_go_through_every_step_of_the_statement(doc):
    _, text = doc
    flow = section(text, 2)
    diagram = flow.split("```mermaid")[1].split("```")[0]
    steps = ["docs/company-knowledge-base/", "setup()", "Qdrant", "retrieve()", "generate_answer()", "LLM", "answer"]
    for word in [*steps, "nexova_knowledge", "query(", "embed(", "POST /knowledge/query"]:
        assert word in diagram, word
    assert re.findall(r"(?m)^(\d)\. ", flow) == [str(number) for number in range(1, 10)]
    for source in rag.SOURCE_DOCUMENTS:
        assert rag.file_name(source) in flow


def test_the_signatures_written_are_the_ones_of_the_code(doc):
    _, text = doc
    for function in (pipeline.retrieve, pipeline.generate_answer, pipeline.query, rag.embed):
        written = f"{function.__name__}{inspect.signature(function)}".replace("'", "")
        assert written in text, written


# ---------------------------------------------------------------- chunking


def test_the_chunking_section_gives_the_strategy_the_reason_the_units_and_the_sizes(doc):
    language, text = doc
    chunking = section(text, 4)
    assert f"{rag.MAX_CHARS:,}" in chunking and "--stats" in chunking
    for word in {"en": ("no overlap", "Why it fits this corpus", "Repeated in every part", "Never cut", "22 %"),
                 "es": ("sin solapamiento", "Por qué encaja con este corpus", "Se repite en cada parte", "Nunca se cortan", "22 %")}[language]:
        assert word in chunking, word
    assert [row[0].strip("`") for row in size_table(language, chunking)] == list(rag.SOURCE_DOCUMENTS)


def test_the_example_is_what_the_cutter_really_does(doc):
    _, text = doc
    chunking = section(text, 4)
    made_up = chunking.split("```markdown\n")[1].split("```")[0]
    shown = chunking.split("```text\n")[1].split("\n```")[0]
    chunks = rag.chunk_document(made_up, "pricing-model", max_chars=110)
    assert len(chunks) == 2 and chunks[1].text == shown


def test_while_the_documents_are_missing_no_count_is_given_and_when_they_arrive_it_has_to_be_filled_in(doc):
    language, text = doc
    here = all((rag.KNOWLEDGE_BASE / rag.file_name(source)).is_file() for source in rag.SOURCE_DOCUMENTS)
    table = size_table(language, section(text, 4))
    if not here:
        assert all(row[1] == row[2] == PENDING[language] for row in table)
    else:
        measured = {item["source_document"]: item for item in rag.chunk_statistics(rag.prepare_chunks())}
        assert [row[1:] for row in table] == [[str(measured[s]["chunks"]), f"{measured[s]['min_chars']}-{measured[s]['max_chars']}"] for s in rag.SOURCE_DOCUMENTS]


# ---------------------------------------------------------------- embedding practices


def test_the_embedding_section_covers_every_point_of_the_statement(doc):
    language, text = doc
    practices = section(text, 5)
    for word in ("EMBEDDING_MODEL_ID", "GENERATION_MODEL_ID", "4Geeks", "embed(text: str) -> list[float]", "min_score", "MIN_SCORE", "nexova_knowledge", "payload.text"):
        assert word in practices, word
    for word in {"en": ("Dimension", "Cosine", "preprocessing", "have to be different", "how it was tuned"),
                 "es": ("Dimensión", "Coseno", "Preprocesado", "Tienen que ser distintos", "cómo se afinó")}[language]:
        assert word in practices, word
    assert "models.Distance.COSINE" in (REPO / "data" / "process" / "rag.py").read_text(encoding="utf-8")


def test_what_is_said_about_the_preprocessing_is_true():
    text = "﻿# Título **Con** Énfasis\r\n\r\n---\r\n\r\nCuerpo con MAYÚSCULAS, acentos y **negrita** [enlace](http://example.test) de la `casa`.\r\n"
    chunk = rag.chunk_document(text.lstrip("﻿"), "pricing-model")[0]
    assert chunk.text == "Título Con Énfasis\n\nCuerpo con MAYÚSCULAS, acentos y **negrita** [enlace](http://example.test) de la `casa`."
    assert chunk.payload["text"] == chunk.text
    assert 'read_text(encoding="utf-8-sig")' in (REPO / "data" / "process" / "rag.py").read_text(encoding="utf-8")  # the BOM


def test_the_facts_measured_with_the_real_models_are_given(doc, monkeypatch):
    """Model IDs, dimension, threshold and Recall@3 are in the summary and agree with the code. Nothing is left as pending."""
    language, text = doc
    for name in ("LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    for call, arguments in ((rag._request_embedding, ("x", "model")), (pipeline._request_completion, ("system", "message", "model"))):
        with pytest.raises(rag.KnowledgeBaseError, match="LLM_BASE_URL and LLM_API_KEY not set"):
            call(*arguments)
    practices = section(text, 5)
    assert "/embeddings" in practices and "/chat/completions" in practices and "--list-models" in practices
    assert f"{rag.MODEL_TIMEOUT_SECONDS} " in practices and "40 " in practices  # the wait, and the request limit of the service
    assert f"MIN_SCORE = {pipeline.MIN_SCORE:.2f}" in practices and "0.129" in practices and "0.285" in practices
    models = [row for row in rows(practices) if row[-1] in ("`EMBEDDING_MODEL_ID`", "`GENERATION_MODEL_ID`")]
    ids = [row[1].strip("`") for row in models]
    assert len(ids) == 2 and len(set(ids)) == 2 and all("/" in model for model in ids) and "embed" in ids[0]
    state = text.split("## 1.")[0]
    assert PENDING[language] not in state
    for value in (*ids, "1024", f"{pipeline.MIN_SCORE:.2f}", "100 %", "12", "13"):
        assert value in state, value
    assert rag_eval.TEST_QUERIES.exists() and len(rag_eval.load_queries()) == 12 and len(rag.prepare_chunks()) == 13
    assert {"en": "still happen sometimes", "es": "siguen pasando a veces"}[language] in section(text, 10)  # the failures are told too


# ---------------------------------------------------------------- the rest matches the code


def test_the_data_of_a_point_the_collection_and_the_numbers_are_the_ones_of_the_code(doc):
    _, text = doc
    fields = [row[0].strip("`") for row in rows(section(text, 6))[2:]]
    assert fields == list(rag.Chunk("pricing-model", "s", 0, "t").payload)
    for value in (rag.COLLECTION, rag.COMPANY, rag.LANGUAGE, *rag.SOURCE_DOCUMENTS):
        assert f"`{value}`" in section(text, 6) or value == rag.COLLECTION and value in text, value
    assert f"({inspect.signature(pipeline.retrieve).parameters['k'].default})" in section(text, 2)
    assert str(rag.MIN_CHUNKS_PER_DOCUMENT) in section(text, 2) and f"{rag_eval.TARGET_PERCENT} %" in text
    schemas = (REPO / "services" / "api" / "knowledge" / "schemas.py").read_text(encoding="utf-8")
    assert "MAX_QUESTION_LENGTH = 2000" in schemas and "2,000" in section(text, 8)
    assert "TIMEOUT_MS = 60_000" in (REPO / "uis" / "backoffice" / "src" / "lib" / "knowledge.ts").read_text(encoding="utf-8") and "60 " in section(text, 8)


def test_the_prompt_rules_listed_are_as_many_as_the_ones_sent(doc):
    _, text = doc
    sent = re.findall(r"(?m)^(\d+)\. ", pipeline.SYSTEM_PROMPT)
    listed = re.findall(r"(?m)^(\d+)\. ", section(text, 7))
    assert listed == sent == [str(number) for number in range(1, 11)]


def test_every_setting_and_compose_version_named_exists(doc):
    _, text = doc
    example = (REPO / "services" / "api" / ".env.example").read_text(encoding="utf-8")
    for name in set(re.findall(r"`((?:LLM|QDRANT|RAG|EMBEDDING|GENERATION)_[A-Z_]+)`", text)):
        assert f"{name}=" in example, name
    version = re.search(r"image: qdrant/qdrant:v(\d+\.\d+)", (REPO / "docker-compose.yml").read_text(encoding="utf-8")).group(1)
    assert f"Qdrant {version}" in section(text, 3)
