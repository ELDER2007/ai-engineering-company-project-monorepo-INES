"""Indexing the knowledge base (RAG): preparing the documents, embedding and storing them (``data/process/rag.py``). Search and answers: ``test_rag.py``.

**The documents of these tests are made up** ("ficticio"): they only have the shapes a company document can have. Nothing in them is a fact of Nexova.
The vectors are made up too, and Qdrant runs in memory: neither a model nor a server is needed.
"""

from __future__ import annotations

import inspect
import json
import re
from pathlib import Path

import pytest

from data.process import rag

REPO = Path(__file__).resolve().parents[2]
BRIEFING = (REPO / "Nexova-RAG.md").read_text(encoding="utf-8")

FAKE = """# Documento ficticio

Introducción inventada para las pruebas.

---

## Primera **sección** [ficticia](http://example.test)

Un párrafo inventado con la cifra 111 %.

```
# esto no es un título: está dentro de un bloque de código
```

## Tabla ficticia

Los valores inventados son estos:

| Concepto ficticio | Valor |
| --- | ---: |
| Alfa | 111 |
| Beta | 222 |
| Gamma | 333 |
| Delta | 444 |

### Subsección ficticia

- Primer punto inventado
  - con un subpunto de 555 días
- Segundo punto inventado
- Tercer punto inventado
"""


def chunks_of(markdown: str, max_chars: int = rag.MAX_CHARS) -> list[rag.Chunk]:
    return rag.chunk_document(markdown, "pricing-model", max_chars)


def body(chunk: rag.Chunk) -> str:
    return chunk.text.split("\n\n", 1)[1]


def written_lines(markdown: str) -> list[str]:
    """Every line that says something: not blank, not a title outside code, not a horizontal rule."""
    inside, out = False, []
    for line in markdown.split("\n"):
        if line.startswith("```"):
            inside = not inside
        if line.strip() and not (not inside and (re.match(r"^#{1,6}\s", line) or line.strip() == "---")):
            out.append(line)
    return out


# ================================================================ the data of the briefing


def test_the_payload_has_exactly_the_fields_of_the_briefing_and_the_allowed_documents():
    example = BRIEFING.split("## 3. Estructura de Datos de Dominio")[1].split("```json")[1].split("```")[0]
    keys = re.findall(r'^    "(\w+)":', example, flags=re.M)
    chunk = chunks_of(FAKE)[0]
    assert list(chunk.payload) == keys and set(re.findall(r'^  "(\w+)":', example, flags=re.M)) == {"id", "vector", "payload"}
    allowed = re.search(r'"source_document": "([^"]+)"', example).group(1).split(" | ")
    assert list(rag.SOURCE_DOCUMENTS) == allowed
    assert chunk.payload["company"] == "nexova" and chunk.payload["language"] == "es"
    json.dumps(chunk.payload)  # it can travel to Qdrant as it is


def test_the_collection_the_minimum_and_the_four_file_names_are_the_ones_of_the_briefing():
    assert f"`{rag.COLLECTION}`" in BRIEFING and rag.COLLECTION == "nexova_knowledge"
    assert "al menos 3 chunks" in BRIEFING and rag.MIN_CHUNKS_PER_DOCUMENT == 3
    for source in rag.SOURCE_DOCUMENTS:
        assert f"[`{rag.file_name(source)}`]" in BRIEFING, source
    assert rag.KNOWLEDGE_BASE == REPO / "docs" / "company-knowledge-base" and "docs/company-knowledge-base/" in BRIEFING


# ================================================================ cutting the documents


def test_a_section_is_named_by_its_title_and_its_text_says_where_it_comes_from():
    chunks = chunks_of(FAKE)
    assert [chunk.section for chunk in chunks] == ["Documento ficticio", "Primera sección ficticia", "Tabla ficticia", "Subsección ficticia"]
    assert chunks[3].text.startswith("Documento ficticio > Tabla ficticia > Subsección ficticia\n\n- Primer punto")
    assert [chunk.chunk_index for chunk in chunks] == [0, 1, 2, 3]


def test_a_hash_inside_a_code_block_is_not_a_title_and_a_separator_line_says_nothing():
    chunks = chunks_of(FAKE)
    assert "# esto no es un título" in chunks[1].text and all(chunk.section != "esto no es un título: está dentro de un bloque de código" for chunk in chunks)
    assert "---\n" not in chunks[0].text and not chunks[0].text.endswith("---")


def test_a_title_without_text_makes_no_empty_chunk_and_text_before_any_title_is_kept():
    chunks = chunks_of("Texto ficticio suelto.\n\n# Uno\n\n## Dos\n\nAlgo inventado.\n")
    assert [(chunk.section, body(chunk) if "\n\n" in chunk.text else chunk.text) for chunk in chunks] == [("pricing-model", "Texto ficticio suelto."), ("Dos", "Algo inventado.")]


@pytest.mark.parametrize("max_chars", [1, 40, 80, 120, 200, 10_000])
def test_no_written_line_is_lost_changed_or_reordered_whatever_the_size(max_chars):
    chunks = chunks_of(FAKE, max_chars)
    kept = [line for chunk in chunks for line in (body(chunk)).split("\n") if line.strip()]
    expected = written_lines(FAKE)
    # a cut table repeats its introduction and its header in every part; apart from that, the same lines in the same order
    repeated = {"Los valores inventados son estos:", "| Concepto ficticio | Valor |", "| --- | ---: |"}
    assert [line for line in kept if line not in repeated] == [line for line in expected if line not in repeated]
    assert set(expected) <= set(kept)


def test_every_part_of_a_cut_table_carries_its_header_and_the_sentence_that_introduces_it_goes_first():
    parts = [chunk for chunk in chunks_of(FAKE, 100) if chunk.section == "Tabla ficticia"]
    assert len(parts) > 1
    for part in parts:
        table = [line for line in body(part).split("\n") if line.startswith("|")]
        assert table[:2] == ["| Concepto ficticio | Valor |", "| --- | ---: |"] and len(table) > 2, part.text
    assert body(parts[0]).startswith("Los valores inventados son estos:\n\n| Concepto")


def test_a_sentence_ending_in_a_colon_is_never_left_alone_at_the_end_of_a_chunk():
    for max_chars in (1, 30, 60, 100, 150):
        for chunk in chunks_of(FAKE, max_chars):
            assert not chunk.text.rstrip().endswith(":"), (max_chars, chunk.text)


def test_a_list_is_cut_between_items_and_an_item_keeps_its_sub_items():
    parts = [body(chunk) for chunk in chunks_of(FAKE, 70) if chunk.section == "Subsección ficticia"]
    assert len(parts) > 1 and all(part.startswith("- ") for part in parts)
    assert any("- Primer punto inventado\n  - con un subpunto de 555 días" in part for part in parts)


LEAD = "NUNCA se ofrece en estos casos ficticios:"
CASES = {
    "a list under a sentence of its own paragraph": "{lead}\n\n{items}",
    "a list glued to its sentence": "{lead}\n{items}",
    "a loose list, with blank lines between the items": "{lead}\n\n{loose}",
    "a loose list glued to its sentence": "{lead}\n{loose}",
    "a table": "{lead}\n\n| Caso | Valor |\n| --- | --- |\n{rows}",
    "two sentences that introduce one list": "Regla ficticia general:\n\n{lead}\n\n{items}",
}


@pytest.mark.parametrize("kind", sorted(CASES))
@pytest.mark.parametrize("max_chars", [1, 60, 100, 130, 200, 400])
def test_every_part_of_a_cut_list_or_table_keeps_the_sentence_that_gives_it_its_meaning(kind, max_chars):
    """Without it, "NEVER offered in these cases" would reach the model as a plain list of cases: the rule would be turned around."""
    entries = [f"Caso inventado número {n} con su explicación" for n in range(1, 8)]
    written = CASES[kind].format(lead=LEAD, items="\n".join(f"- {e}" for e in entries), loose="\n\n".join(f"- {e}" for e in entries),
                                 rows="\n".join(f"| {e} | {n}00 |" for n, e in enumerate(entries)))
    chunks = chunks_of(f"# Doc ficticio\n\n## Regla\n\n{written}\n", max_chars)
    for entry in entries:
        holders = [chunk for chunk in chunks if entry + " " in chunk.text + " " or f"{entry}\n" in chunk.text]
        assert holders, entry
        assert all(LEAD in chunk.text for chunk in holders), (kind, max_chars, holders[0].text)


def test_a_long_paragraph_is_never_cut_even_if_it_is_longer_than_the_target():
    paragraph = "Regla inventada que no se puede partir: " + "palabra " * 100 + "salvo aprobación ficticia."
    chunks = chunks_of(f"# T\n\n## S\n\nAntes.\n\n{paragraph}\n\nDespués.\n", 120)
    assert sum(paragraph in chunk.text for chunk in chunks) == 1


def test_windows_line_endings_give_the_same_chunks():
    assert chunks_of(FAKE.replace("\n", "\r\n")) == chunks_of(FAKE)


def test_the_ids_are_valid_unique_and_the_same_every_time():
    first, again = chunks_of(FAKE), chunks_of(FAKE)
    ids = [chunk.id for chunk in first]
    assert ids == [chunk.id for chunk in again] and len(set(ids)) == len(ids)
    assert all(re.fullmatch(r"[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}", value) for value in ids)
    assert rag.chunk_document(FAKE, "service-lines")[0].id != first[0].id


def test_an_unknown_document_or_size_is_refused():
    with pytest.raises(rag.KnowledgeBaseError, match="unknown source_document"):
        rag.chunk_document(FAKE, "discounts")
    with pytest.raises(rag.KnowledgeBaseError, match="max_chars"):
        chunks_of(FAKE, 0)


def write_fake_base(folder: Path, skip: str | None = None, short: str | None = None) -> Path:
    for source in rag.SOURCE_DOCUMENTS:
        if source != skip:
            (folder / rag.file_name(source)).write_text("# Corto ficticio\n\nUna sola sección.\n" if source == short else FAKE, encoding="utf-8")
    return folder


def test_the_four_documents_are_prepared_and_each_numbers_its_chunks_from_zero(tmp_path):
    chunks = rag.prepare_chunks(write_fake_base(tmp_path))
    assert [source for source in dict.fromkeys(chunk.source_document for chunk in chunks)] == list(rag.SOURCE_DOCUMENTS)
    for source in rag.SOURCE_DOCUMENTS:
        mine = [chunk.chunk_index for chunk in chunks if chunk.source_document == source]
        assert mine == list(range(len(mine))) and len(mine) >= 3


def test_a_missing_document_stops_everything_and_is_named(tmp_path):
    with pytest.raises(rag.KnowledgeBaseError, match="nexova-pricing-model.es.md"):
        rag.prepare_chunks(write_fake_base(tmp_path, skip="pricing-model"))


def test_a_document_with_fewer_than_three_chunks_is_refused(tmp_path):
    with pytest.raises(rag.KnowledgeBaseError, match="hiring-process-sla.es.md gives 1 chunks"):
        rag.prepare_chunks(write_fake_base(tmp_path, short="hiring-process-sla"))


# ================================================================ storing the vectors

import qdrant_client  # noqa: E402  (a dependency of the project: if it is missing the tests must FAIL, never be skipped in silence)


@pytest.fixture
def client():
    return qdrant_client.QdrantClient(":memory:")


def fake_vectors(chunks) -> list[list[float]]:
    return [[1.0, float(position + 1), 0.5] for position, _ in enumerate(chunks)]


def stored(client, collection=rag.COLLECTION) -> dict:
    points, _ = client.scroll(collection, limit=1000, with_payload=True)
    return {str(point.id): point.payload for point in points}


def test_every_chunk_is_stored_with_its_id_and_payload_in_a_cosine_collection(client):
    chunks = chunks_of(FAKE)
    assert rag.store_chunks(client, chunks, fake_vectors(chunks)) == len(chunks)
    assert stored(client) == {chunk.id: chunk.payload for chunk in chunks}
    vectors = client.get_collection("nexova_knowledge").config.params.vectors
    assert vectors.size == 3 and vectors.distance.value == "Cosine"


def test_indexing_twice_leaves_no_copies_and_a_shorter_document_leaves_no_leftovers(client):
    chunks = chunks_of(FAKE)
    rag.store_chunks(client, chunks, fake_vectors(chunks))
    rag.store_chunks(client, chunks, fake_vectors(chunks))
    assert len(stored(client)) == len(chunks)
    shorter = chunks[:2]
    rag.store_chunks(client, shorter, fake_vectors(shorter))
    assert set(stored(client)) == {chunk.id for chunk in shorter}


def test_indexing_one_document_does_not_touch_the_others(client):
    prices, lines = chunks_of(FAKE), rag.chunk_document(FAKE, "service-lines")
    rag.store_chunks(client, prices + lines, fake_vectors(prices + lines))
    rag.store_chunks(client, prices[:1], fake_vectors(prices[:1]))
    assert set(stored(client)) == {chunk.id for chunk in lines + prices[:1]}


def test_the_new_points_are_written_before_the_old_ones_are_removed(client, monkeypatch):
    calls = []
    for name in ("upsert", "delete"):
        real = getattr(client, name)
        monkeypatch.setattr(client, name, lambda *a, _real=real, _name=name, **k: (calls.append(_name), _real(*a, **k))[1])
    chunks = chunks_of(FAKE)
    rag.store_chunks(client, chunks, fake_vectors(chunks))
    assert calls == ["upsert", "delete"]


def test_a_change_of_vector_size_is_reported_and_nothing_is_deleted(client):
    chunks = chunks_of(FAKE)
    rag.store_chunks(client, chunks, fake_vectors(chunks))
    with pytest.raises(rag.KnowledgeBaseError, match="size 3.*size 4"):
        rag.store_chunks(client, chunks, [[1.0, 2.0, 3.0, 4.0]] * len(chunks))
    assert len(stored(client)) == len(chunks)


@pytest.mark.parametrize("change, message", [
    (lambda v: v[:-1], "one vector for each chunk"),
    (lambda v: [v[0][:2], *v[1:]], "same size"),
    (lambda v: [[]] * len(v), "same size"),
    (lambda v: [[float("nan"), 1.0, 1.0], *v[1:]], "the embedding failed"),
    (lambda v: [[0.0, 0.0, 0.0], *v[1:]], "the embedding failed"),
])
def test_vectors_that_cannot_be_right_are_refused_before_anything_is_written(client, change, message):
    chunks = chunks_of(FAKE)
    with pytest.raises(rag.KnowledgeBaseError, match=message):
        rag.store_chunks(client, chunks, change(fake_vectors(chunks)))
    assert not client.collection_exists(rag.COLLECTION)


def test_nothing_to_store_and_repeated_chunks_are_refused(client):
    with pytest.raises(rag.KnowledgeBaseError, match="nothing to store"):
        rag.store_chunks(client, [], [])
    twice = chunks_of(FAKE)[:1] * 2
    with pytest.raises(rag.KnowledgeBaseError, match="same document and chunk_index"):
        rag.store_chunks(client, twice, fake_vectors(twice))


# ================================================================ embed()


@pytest.fixture
def fake_model(monkeypatch):
    """Stands in for the 4Geeks model: the same text always gives the same made-up vector. It records the texts it was asked about."""
    asked = []

    def answer(text, model):
        asked.append(text)
        return [1.0, float(len(text)), float(sum(map(ord, text)) % 997 + 1)]

    monkeypatch.setenv("EMBEDDING_MODEL_ID", "fictitious-embedding-model")
    monkeypatch.delenv("GENERATION_MODEL_ID", raising=False)
    monkeypatch.setattr(rag, "_request_embedding", answer)
    return asked


def test_embed_has_the_signature_of_the_statement():
    signature = inspect.signature(rag.embed, eval_str=True)
    assert list(signature.parameters) == ["text"] and signature.parameters["text"].annotation is str and signature.return_annotation == list[float]


def test_embed_answers_the_vector_of_the_model_as_floats(monkeypatch, fake_model):
    monkeypatch.setattr(rag, "_request_embedding", lambda text, model: (1, 2, 3) if model == "fictitious-embedding-model" else None)
    assert rag.embed("texto ficticio") == [1.0, 2.0, 3.0] and all(type(value) is float for value in rag.embed("texto ficticio"))


@pytest.mark.parametrize("text", ["", "   \n ", None])
def test_embed_refuses_an_empty_text_without_calling_the_model(fake_model, text):
    with pytest.raises(rag.KnowledgeBaseError, match="no text"):
        rag.embed(text)
    assert fake_model == []


@pytest.mark.parametrize("generation", ["fictitious-embedding-model", " FICTITIOUS-Embedding-Model "])
def test_the_generation_model_is_never_used_for_embeddings(monkeypatch, fake_model, generation):
    monkeypatch.setenv("GENERATION_MODEL_ID", generation)
    with pytest.raises(rag.EmbeddingNotAvailable, match="must never be used for embeddings"):
        rag.embed("texto ficticio")
    assert fake_model == []


def test_without_the_id_of_the_embedding_model_it_says_which_setting_is_missing(monkeypatch, fake_model):
    monkeypatch.delenv("EMBEDDING_MODEL_ID")
    monkeypatch.setenv("GENERATION_MODEL_ID", "fictitious-generation-model")  # and it does not fall back to it
    with pytest.raises(rag.EmbeddingNotAvailable, match="EMBEDDING_MODEL_ID is not set"):
        rag.embed("texto ficticio")
    assert fake_model == []


@pytest.mark.parametrize("answer", [None, [], [0.0, 0.0], [1.0, float("inf")], [True, 1.0], ["1", "2"], {"embedding": [1.0]}])
def test_an_answer_of_the_model_that_is_not_a_vector_is_refused(monkeypatch, fake_model, answer):
    monkeypatch.setattr(rag, "_request_embedding", lambda text, model: answer)
    with pytest.raises(rag.KnowledgeBaseError, match="usable vector"):
        rag.embed("texto ficticio")


def test_without_the_access_to_the_models_embed_says_what_is_missing(monkeypatch):
    """The state of a machine without the settings. The call itself is tested in test_rag_models.py."""
    monkeypatch.setenv("EMBEDDING_MODEL_ID", "fictitious-embedding-model")
    for name in ("GENERATION_MODEL_ID", "LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    with pytest.raises(rag.KnowledgeBaseError, match="LLM_BASE_URL and LLM_API_KEY not set"):
        rag.embed("texto ficticio")


# ================================================================ setup()


def unit(vector):
    size = sum(value * value for value in vector) ** 0.5
    return [value / size for value in vector]


def test_setup_indexes_every_chunk_with_the_vector_of_its_own_text(tmp_path, client, fake_model):
    folder = write_fake_base(tmp_path)
    expected = rag.prepare_chunks(folder)
    assert rag.setup(folder, client=client) == len(expected)
    assert fake_model == [chunk.text for chunk in expected]  # embed() was asked about each chunk, once
    points, _ = client.scroll("nexova_knowledge", limit=1000, with_payload=True, with_vectors=True)
    by_id = {str(point.id): point for point in points}
    assert set(by_id) == {chunk.id for chunk in expected}
    for chunk in expected:
        assert by_id[chunk.id].payload == chunk.payload
        assert by_id[chunk.id].vector == pytest.approx(unit(rag.embed(chunk.text)), abs=1e-5)  # a cosine collection keeps vectors of length 1


def test_running_setup_again_adds_no_copies(tmp_path, client, fake_model):
    folder = write_fake_base(tmp_path)
    first = rag.setup(folder, client=client)
    before = stored(client)
    assert rag.setup(folder, client=client) == first and stored(client) == before and len(before) == first


def test_if_the_model_fails_half_way_the_index_stays_as_it_was(tmp_path, client, fake_model, monkeypatch):
    folder = write_fake_base(tmp_path)
    rag.setup(folder, client=client)
    before = stored(client)
    calls = []

    def fails_on_the_third(text, model):
        calls.append(text)
        if len(calls) == 3:
            raise rag.EmbeddingNotAvailable("the fictitious model stopped answering")
        return [1.0, 2.0, 3.0, 4.0]

    monkeypatch.setattr(rag, "_request_embedding", fails_on_the_third)
    for recreate in (False, True):
        calls.clear()
        with pytest.raises(rag.EmbeddingNotAvailable):
            rag.setup(folder, client=client, recreate=recreate)
        assert stored(client) == before


def test_vectors_that_cannot_be_right_do_not_delete_the_collection_even_with_recreate(tmp_path, client, fake_model, monkeypatch):
    folder = write_fake_base(tmp_path)
    rag.setup(folder, client=client)
    before = stored(client)
    sizes = iter(range(2, 10_000))
    monkeypatch.setattr(rag, "_request_embedding", lambda text, model: [1.0] * next(sizes))
    with pytest.raises(rag.KnowledgeBaseError, match="same size"):
        rag.setup(folder, client=client, recreate=True)
    assert stored(client) == before


def test_a_new_vector_size_needs_recreate_and_with_it_the_collection_is_built_again(tmp_path, client, fake_model, monkeypatch):
    folder = write_fake_base(tmp_path)
    written = rag.setup(folder, client=client)
    monkeypatch.setattr(rag, "_request_embedding", lambda text, model: [1.0, 2.0, 3.0, 4.0, 5.0])
    with pytest.raises(rag.KnowledgeBaseError, match="size 3.*size 5"):
        rag.setup(folder, client=client)
    assert rag.setup(folder, client=client, recreate=True) == written and len(stored(client)) == written
    assert client.get_collection("nexova_knowledge").config.params.vectors.size == 5


def test_a_missing_document_stops_setup_before_the_model_or_qdrant_are_used(tmp_path, client, fake_model):
    with pytest.raises(rag.KnowledgeBaseError, match="missing source documents"):
        rag.setup(write_fake_base(tmp_path, skip="objection-handling"), client=client)
    assert fake_model == [] and not client.collection_exists("nexova_knowledge")


def test_setup_connects_to_qdrant_of_the_settings(monkeypatch):
    seen = []
    monkeypatch.setattr(qdrant_client, "QdrantClient", lambda url: seen.append(url))
    monkeypatch.delenv("QDRANT_URL", raising=False)
    rag.qdrant_client_from_settings()
    monkeypatch.setenv("QDRANT_URL", "http://qdrant.example.test:6333")
    rag.qdrant_client_from_settings()
    assert seen == ["http://localhost:6333", "http://qdrant.example.test:6333"]


def test_the_command_says_what_is_wrong_without_a_traceback(tmp_path, capsys):
    assert rag.main(["--folder", str(tmp_path)]) == 1
    assert "ERROR: missing source documents" in capsys.readouterr().err


# ================================================================ chunk count and size per document


def test_the_statistics_count_the_chunks_of_each_document_and_measure_the_embedded_text(tmp_path):
    chunks = rag.prepare_chunks(write_fake_base(tmp_path))
    rows = rag.chunk_statistics(chunks)
    assert [row["source_document"] for row in rows] == list(rag.SOURCE_DOCUMENTS)
    for row in rows:
        sizes = sorted(len(chunk.text) for chunk in chunks if chunk.source_document == row["source_document"])
        assert (row["chunks"], row["min_chars"], row["max_chars"]) == (len(sizes), sizes[0], sizes[-1]) and sizes[0] <= row["median_chars"] <= sizes[-1]


def test_the_stats_option_without_documents_prints_the_error_and_no_table(tmp_path, capsys):
    assert rag.main(["--folder", str(tmp_path), "--stats"]) == 1
    out = capsys.readouterr()
    assert out.out == "" and "missing source documents" in out.err


def test_the_stats_option_needs_neither_a_model_nor_qdrant(tmp_path, capsys, monkeypatch):
    for name in ("embed", "qdrant_client_from_settings", "setup"):
        monkeypatch.setattr(rag, name, lambda *a, **kw: pytest.fail("--stats must only read and cut"))
    assert rag.main(["--folder", str(write_fake_base(tmp_path)), "--stats"]) == 0
    printed = capsys.readouterr().out
    assert all(source in printed for source in rag.SOURCE_DOCUMENTS) and "chunks" in printed


# ================================================================ a note after a table or a list stays with every part of it

NOTE = "los importes ficticios no incluyen impuestos"
NOTES = {
    "in italics": f"*Aviso: {NOTE}.*", "after an escaped asterisk": f"\\* {NOTE.capitalize()}.", "as a quote": f"> {NOTE.capitalize()}.",
    "starting with Nota": f"Nota: {NOTE}.", "starting with Importante in bold": f"**Importante:** {NOTE}.", "starting with Excepción": f"Excepción: {NOTE}.",
    "a short closing sentence without any mark": f"Recuerda que {NOTE}.",
}
BODIES = {
    "a table": "Importes ficticios:\n\n| Plan | Importe |\n| --- | --- |\n" + "".join(f"| Plan ficticio {n} | {n}11 USD |\n" for n in range(1, 8)),
    "a table without a sentence before it": "| Plan | Importe |\n| --- | --- |\n" + "".join(f"| Plan ficticio {n} | {n}11 USD |\n" for n in range(1, 8)),
    "a list": "Importes ficticios:\n\n" + "".join(f"- Plan ficticio {n}: {n}11 USD al mes\n" for n in range(1, 8)),
}


@pytest.mark.parametrize("body_kind", sorted(BODIES))
@pytest.mark.parametrize("note_kind", sorted(NOTES))
@pytest.mark.parametrize("max_chars", [1, 90, 150, 300])
def test_every_part_of_a_cut_table_or_list_keeps_the_note_that_follows_it(body_kind, note_kind, max_chars):
    """Without it a price would reach the model without its condition."""
    chunks = chunks_of(f"# Doc ficticio\n\n## Tarifas\n\n{BODIES[body_kind]}\n{NOTES[note_kind]}\n", max_chars)
    with_amounts = [chunk for chunk in chunks if " USD" in chunk.text]
    assert with_amounts
    assert all(NOTE in chunk.text.casefold() for chunk in with_amounts), (body_kind, note_kind, max_chars, with_amounts[0].text)


def test_a_note_in_the_middle_of_a_section_stays_with_what_is_before_it():
    text = f"# D\n\n## S\n\n{BODIES['a table']}\nNota: {NOTE}.\n\n{'Otro párrafo ficticio largo. ' * 20}\n"
    chunks = chunks_of(text, 150)
    assert all(NOTE in chunk.text for chunk in chunks if " USD" in chunk.text)
    assert sum("Otro párrafo ficticio" in chunk.text for chunk in chunks) == 1


def test_a_long_ordinary_paragraph_after_a_table_is_not_copied_into_every_part():
    long = "Explicación ficticia general que no condiciona ningún importe. " * 8
    chunks = chunks_of(f"# D\n\n## S\n\n{BODIES['a table']}\n{long}\n", 150)
    assert sum(long.strip() in chunk.text for chunk in chunks) == 1


def test_a_sentence_that_introduces_what_comes_next_is_not_taken_for_a_note():
    text = f"# D\n\n## S\n\n{BODIES['a table']}\nImportante, casos ficticios:\n\n- Caso ficticio uno\n- Caso ficticio dos\n"
    chunks = chunks_of(text, 150)
    assert all("Importante, casos ficticios:" not in chunk.text for chunk in chunks if " USD" in chunk.text)
    assert all("Importante, casos ficticios:" in chunk.text for chunk in chunks if "Caso ficticio" in chunk.text)


# ================================================================ clear messages instead of a traceback


def test_a_document_that_is_not_utf8_is_named_in_the_error(tmp_path):
    folder = write_fake_base(tmp_path)
    (folder / rag.file_name("pricing-model")).write_bytes("# Título\n\ntarifa ficticia número uno".encode("latin-1"))
    with pytest.raises(rag.KnowledgeBaseError, match="nexova-pricing-model.es.md is not UTF-8"):
        rag.prepare_chunks(folder)


@pytest.mark.parametrize("recreate", [False, True])
def test_with_qdrant_down_setup_says_so_and_how_to_start_it(tmp_path, fake_model, recreate):
    down = qdrant_client.QdrantClient(url="http://127.0.0.1:1", timeout=2, check_compatibility=False)
    with pytest.raises(rag.KnowledgeBaseError, match="docker compose up -d qdrant"):
        rag.setup(write_fake_base(tmp_path), client=down, recreate=recreate)


def test_the_command_with_qdrant_down_prints_one_clear_line(tmp_path, capsys, fake_model, monkeypatch):
    monkeypatch.setenv("QDRANT_URL", "http://127.0.0.1:1")
    assert rag.main(["--folder", str(write_fake_base(tmp_path))]) == 1
    error = capsys.readouterr().err
    assert error.startswith("ERROR: the vector database cannot answer") and "Traceback" not in error


def test_the_folder_of_the_knowledge_base_explains_which_files_go_in_it():
    for name in ("README.md", "README.es.md"):
        text = (rag.KNOWLEDGE_BASE / name).read_text(encoding="utf-8")
        assert all(f"`{rag.file_name(source)}`" in text for source in rag.SOURCE_DOCUMENTS), name


def test_other_files_of_the_folder_are_never_indexed(tmp_path):
    folder = write_fake_base(tmp_path)
    expected = rag.prepare_chunks(folder)
    for extra in ("README.md", "README.es.md", "nexova-pricing-model.en.md", "notas.txt"):
        (folder / extra).write_text("# Archivo que no es un documento fuente\n\n## A\n\nTEXTO AJENO FICTICIO.\n", encoding="utf-8")
    assert rag.prepare_chunks(folder) == expected

