"""Knowledge base of Nexova (RAG), preparation and indexing: from the company documents to their vectors in Qdrant.

One function for each responsibility, so that any can be replaced without touching the others (nor the search and the generation of the answer):

* ``prepare_chunks(folder)``: reads the four source documents and cuts them into chunks. Pure text: no network, no model, no database.
* ``embed(text)``: the vector of one text, from the EMBEDDING model (never the generation one). The same function for the chunks and for the question.
  The model is reached through an OpenAI-compatible API (``call_model_api``), the form of the official 4Geeks lesson "simple RAG with FastAPI and Qdrant".
  Its address, key and ID come from the settings (``LLM_BASE_URL``, ``LLM_API_KEY``, ``EMBEDDING_MODEL_ID``): none of them is written here.
* ``store_chunks(client, chunks, vectors)``: writes chunks and their vectors into the collection. It does not know which model made the vectors.
* ``setup()``: the three above, in order. It is what indexes the knowledge base.

The data of every chunk is the one of section 3 of ``Nexova-RAG.md``; the collection is ``nexova_knowledge``.

**Running ``setup()`` again adds no copies.** Chosen strategy: DETERMINISTIC IDS. The id of a chunk comes from its document and position, so it is written
over itself; what no longer exists in the documents is removed afterwards. Every vector is computed BEFORE Qdrant is touched: if the model fails half way,
the index stays as it was. ``recreate=True`` deletes the collection and builds it again, which is what a change of embedding model needs.

From the root of the repository, with the settings in ``services/api/.env`` and Qdrant running (``docker compose up -d qdrant``)::

    uv run --project services/api --env-file services/api/.env python -m data.process.rag            # add --recreate to build the collection again

**How a document is cut.** Faithfulness comes first: no amount, percentage or deadline of an answer may differ from the documents, so a cut must never
separate a figure from what it refers to. The four documents of Nexova have one title each and no subtitles: their ideas are told apart by their blocks.

1. A chunk is ONE UNIT OF MEANING: a paragraph, or a list or table, together with the sentences that introduce it and the notes about it. A title or a
   subtitle always starts new units. The text of a chunk starts with the trail of titles, so that every figure says what it belongs to.
2. A NOTE about what is before it travels with it: it is recognised by its mark (Nota, Importante, Excepción, italics, a quote...), because it refers
   back ("Estos tiempos son promedios...") or because it is a short sentence that closes the section right after a table or a list.
3. A list of ENTRIES ("Name: a long description", like the three service lines) gives one chunk per entry, each with the sentence that introduces the
   list and with its notes: what applies to all of them goes with each.
4. A unit longer than ``max_chars`` is cut: a table between its rows, a list between its items. EVERY part repeats the introduction and the notes, and
   every part of a table repeats its header: "never offered in these cases:" must not turn into a plain list of cases. An item keeps its sub-items.
5. A line is never cut, and neither is a paragraph. A piece too small to stand alone (under ``MIN_UNIT_CHARS``) joins its neighbour.

``section`` is the title or subtitle the chunk is under. When a section holds several units that name themselves (a label before its list, a quoted
question, the name of an entry), that name is used: it is the subtitle the author wrote.
"""

from __future__ import annotations

import json
import math
import os
import re
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections.abc import Sequence
from dataclasses import dataclass
from pathlib import Path

COMPANY = "nexova"
COLLECTION = "nexova_knowledge"  # the exact name asked for by the briefing
SOURCE_DOCUMENTS = ("service-lines", "pricing-model", "hiring-process-sla", "objection-handling")  # the values the briefing allows
LANGUAGE = "es"
KNOWLEDGE_BASE = Path(__file__).resolve().parents[2] / "docs" / "company-knowledge-base"
MIN_CHUNKS_PER_DOCUMENT = 3  # asked for by the briefing (section 5)
MAX_CHARS = 1200  # of the body of a chunk: only a unit longer than this is cut. To be reviewed with the embedding model
MIN_UNIT_CHARS = 80  # a shorter piece says too little to be found on its own: it joins its neighbour
CATALOGUE_ENTRY_CHARS = 150  # "Name: description" entries this long are each a subject of their own
MAX_LABEL_CHARS = 80
MODEL_TIMEOUT_SECONDS = 60  # the longest wait for one answer of a model
LIMIT_ATTEMPTS = 3  # tries of the batch work when the service says its request limit is reached (HTTP 429)
MAX_LIMIT_WAIT_SECONDS = 65  # the longest wait between two of those tries
DEFAULT_QDRANT_URL = "http://localhost:6333"  # Qdrant of docker-compose.yml seen from this machine; QDRANT_URL changes it
_ID_NAMESPACE = uuid.uuid5(uuid.NAMESPACE_URL, "https://nexova.example/knowledge-base")

_HEADING = re.compile(r"^(#{1,6})[ \t]+(.+?)(?:[ \t]+#+)?[ \t]*$")
_FENCE = re.compile(r"^[ \t]*(```|~~~)")
_RULE = re.compile(r"^[ \t]*([-*_])(?:[ \t]*\1){2,}[ \t]*$")
_LIST_ITEM = re.compile(r"^(?:[-*+]|\d+[.)])[ \t]+")  # a TOP-LEVEL item: no indentation
# how a note usually starts: a quote, an escaped asterisk, a single italic mark, or one of these words (also in bold)
_NOTE_MARK = re.compile(r"^(?:>|\\\*|\(\*\)|¹|[*_](?![*_\s])|[*_]*(?:notas?|importante|aviso|excepci[oó]n(?:es)?|condici[oó]n(?:es)?|atenci[oó]n|ojo)\b)", re.IGNORECASE)
_BACK_REFERENCE = re.compile(r"^[*_]*(?:est[eao]s?|dich[ao]s?)\b", re.IGNORECASE)  # "Estos tiempos...", "Dicha garantía...": about what is before
_ENTRY_NAME = re.compile(r"^(?:[-*+]|\d+[.)])[ \t]+(?P<name>[^:]{3,90}?):\s")
SHORT_CLOSING_NOTE = 200  # characters: an unmarked sentence this short that closes a section after a table or a list is taken for a note about it


class KnowledgeBaseError(ValueError):
    """The documents, the settings or the vectors are not what the knowledge base needs."""


class EmbeddingNotAvailable(KnowledgeBaseError):
    """No vector can be obtained: the embedding model is not set up or cannot be reached."""


class ModelApiError(KnowledgeBaseError):
    """The API of the models is not set up, cannot be reached or answered something unusable."""

    def __init__(self, message: str, retry_after: float | None = None):
        super().__init__(message)
        self.retry_after = retry_after  # seconds, only when the service refused because of its request limit


@dataclass(frozen=True)
class Chunk:
    source_document: str
    section: str
    chunk_index: int
    text: str
    language: str = LANGUAGE
    company: str = COMPANY

    @property
    def id(self) -> str:
        """The same chunk of the same document always has the same id: indexing again overwrites it instead of adding a copy."""
        return str(uuid.uuid5(_ID_NAMESPACE, f"{self.company}/{self.source_document}/{self.language}/{self.chunk_index}"))

    @property
    def payload(self) -> dict:
        return {"company": self.company, "source_document": self.source_document, "section": self.section, "language": self.language,
                "chunk_index": self.chunk_index, "text": self.text}


def file_name(source_document: str) -> str:
    return f"{COMPANY}-{source_document}.{LANGUAGE}.md"


# ================================================================ 1. prepare the documents


def _plain(title: str) -> str:
    """A title without Markdown marks, to be used as the name of a section."""
    title = re.sub(r"\[([^\]]*)\]\([^)]*\)", r"\1", title)
    return re.sub(r"[*`]+", "", title).strip()


def _sections(markdown: str) -> list[tuple[list[str], list[str]]]:
    """``(trail of titles, lines of the body)`` for every part of the document that has something written."""
    found: list[tuple[list[str], list[str]]] = []
    titles: list[tuple[int, str]] = []
    body: list[str] = []
    fence = None

    def close() -> None:
        if any(line.strip() for line in body):
            found.append(([title for _, title in titles], list(body)))
        body.clear()

    for line in markdown.split("\n"):
        mark = _FENCE.match(line)
        if mark and fence in (None, mark.group(1)):
            fence = None if fence else mark.group(1)
            body.append(line)
            continue
        heading = None if fence else _HEADING.match(line)
        if heading:
            close()
            level = len(heading.group(1))
            titles[:] = [item for item in titles if item[0] < level] + [(level, _plain(heading.group(2)))]
        elif not fence and _RULE.match(line) and (not body or not body[-1].strip()):
            continue  # a horizontal line that only separates: it says nothing
        else:
            body.append(line)
    close()
    return found


def _kind(line: str) -> str:
    return "table" if line.lstrip().startswith("|") else "text"


def _blocks(lines: list[str]) -> list[str]:
    """Paragraphs, lists, tables and code blocks. A table is a block of its own even without a blank line around it; a code block is never opened."""
    blocks: list[list[str]] = [[]]
    fence = None
    for line in lines:
        mark = _FENCE.match(line)
        if mark and fence in (None, mark.group(1)):
            fence = None if fence else mark.group(1)
        elif not fence:
            if not line.strip():
                blocks.append([])
                continue
            if blocks[-1] and _kind(blocks[-1][-1]) != _kind(line) and not _FENCE.match(blocks[-1][-1]):
                blocks.append([])
        blocks[-1].append(line)
    return _join_loose_lists(["\n".join(block).rstrip() for block in blocks if any(line.strip() for line in block)])


def _join_loose_lists(blocks: list[str]) -> list[str]:
    """A list may leave blank lines between its items (or inside one): it is still ONE list."""
    joined: list[str] = []
    for block in blocks:
        first = block.split("\n", 1)[0]
        goes_on = _LIST_ITEM.match(first) or (first[:1] in (" ", "\t") and _kind(first) != "table")
        if joined and goes_on and any(_LIST_ITEM.match(line) for line in joined[-1].split("\n")):
            joined[-1] += "\n\n" + block
        else:
            joined.append(block)
    return joined


def _introduces(block: str) -> bool:
    return block.rstrip(" *_").endswith(":")


def _is_table_or_list(block: str) -> bool:
    lines = block.split("\n")
    return all(_kind(line) == "table" for line in lines) or any(_LIST_ITEM.match(line) for line in lines)


def _is_note(block: str, before: str, closes_the_section: bool) -> bool:
    """Whether ``block`` says something ABOUT what is before it, so that it must not be separated from it."""
    if _introduces(block) or _is_table_or_list(block) or _FENCE.match(block):
        return False
    return bool(_NOTE_MARK.match(block) or _BACK_REFERENCE.match(block)) or (closes_the_section and len(block) <= SHORT_CLOSING_NOTE and _is_table_or_list(before))


def _groups(blocks: list[str]) -> list[tuple[list[str], list[str]]]:
    """What must travel together: ``(a block with the sentences that introduce it, the notes about it)``."""
    groups: list[tuple[list[str], list[str]]] = []
    for position, block in enumerate(blocks):
        if groups and not groups[-1][1] and _introduces(groups[-1][0][-1]):
            groups[-1][0].append(block)
        elif groups and _is_note(block, groups[-1][0][-1], position == len(blocks) - 1):
            groups[-1][1].append(block)
        else:
            groups.append(([block], []))
    return groups


def _pack(pieces: list[str], limit: int, glue: str) -> list[str]:
    """Join consecutive pieces while they fit in ``limit``. A piece is never cut."""
    packed: list[str] = []
    for piece in pieces:
        if packed and len(packed[-1]) + len(glue) + len(piece) <= limit:
            packed[-1] += glue + piece
        else:
            packed.append(piece)
    return packed


def _items(lines: list[str]) -> tuple[str, list[str]]:
    """``(what comes before the first item, the top-level items)``. A sub-item or the rest of a sentence belongs to the item above."""
    introduction, items = [], []
    for line in lines:
        if _LIST_ITEM.match(line):
            items.append(line)
        elif items:
            items[-1] += "\n" + line
        else:
            introduction.append(line)
    return "\n".join(introduction).rstrip(), items


def _split_block(block: str, limit: int) -> list[str]:
    """A block that is too long: a table between its rows (the header goes with every part), a list between its items. Anything else stays whole."""
    lines = block.split("\n")
    if len(block) <= limit or _FENCE.match(lines[0]):
        return [block]
    if len(lines) > 3 and all(_kind(line) == "table" for line in lines) and re.fullmatch(r"[ \t|:-]+", lines[1]):
        header = "\n".join(lines[:2])
        return [f"{header}\n{rows}" for rows in _pack(lines[2:], limit - len(header) - 1, "\n")]
    introduction, items = _items(lines)
    if items:
        if not introduction:
            return [part.rstrip() for part in _pack(items, limit, "\n")]
        if len(items) < 2:
            return [block]
        return [f"{introduction}\n{part.rstrip()}" for part in _pack(items, limit - len(introduction) - 1, "\n")]  # every part carries it
    return [block]


def _catalogue(block: str) -> tuple[str, list[tuple[str, str]]] | None:
    """``(introduction, [(name, entry)])`` when the block is a list of long "Name: description" entries, each a subject of its own. Otherwise None."""
    introduction, items = _items(block.split("\n"))
    entries = []
    for item in items:
        named = _ENTRY_NAME.match(item)
        if not named or len(item.rstrip()) < CATALOGUE_ENTRY_CHARS:
            return None
        entries.append((_plain(" ".join(named.group("name").split())), item.rstrip()))
    return (introduction, entries) if len(entries) > 1 else None


def _label(main: list[str]) -> str | None:
    """The name a unit gives itself: a quoted question on its first line, or a short label ending in ":" before a list or a table."""
    first = main[0].split("\n", 1)[0].strip()
    if len(first) > 2 and first[0] in '"“«' and first[-1] in '"”»':
        return _plain(first[1:-1])
    labels_a_list = first.endswith(":") and len(first) <= MAX_LABEL_CHARS and not _LIST_ITEM.match(first) and not first.startswith("|")
    return _plain(first[:-1]) if labels_a_list and any(_is_table_or_list(block) for block in main) else None


def _glue(*pieces: str) -> str:
    return "\n\n".join(piece for piece in pieces if piece)


Unit = tuple[int, str | None, str]  # (which unit of meaning it belongs to, the name it gives itself, its text)


def _join_small(units: list[Unit], limit: int) -> list[Unit]:
    """A piece too small to stand alone joins the next one (or the one before, at the end). Parts of the same cut unit are never joined again."""
    out: list[Unit] = []
    waiting: Unit | None = None
    for number, label, body in units:
        if waiting is not None:
            if waiting[0] != number and len(waiting[2]) + 2 + len(body) <= limit:
                label, body = label or waiting[1], _glue(waiting[2], body)
            else:
                out.append(waiting)
            waiting = None
        if len(body) < MIN_UNIT_CHARS:
            waiting = (number, label, body)
        else:
            out.append((number, label, body))
    if waiting is not None:
        if out and out[-1][0] != waiting[0] and len(out[-1][2]) + 2 + len(waiting[2]) <= limit:
            out[-1] = (out[-1][0], out[-1][1], _glue(out[-1][2], waiting[2]))
        else:
            out.append(waiting)
    return out


def _cut(lines: list[str], limit: int) -> list[Unit]:
    """The units of meaning of one section, in reading order."""
    units: list[Unit] = []
    number = 0
    for main, notes in _groups(_blocks(lines)):
        *introduction, last = main
        head, tail = _glue(*introduction), _glue(*notes)
        catalogue = _catalogue(last)
        if catalogue:
            opening, entries = catalogue
            for name, entry in entries:
                number += 1
                units.append((number, name, _glue(head, f"{opening}\n{entry}" if opening else entry, tail)))
            continue
        number += 1
        label = _label(main)
        whole = _glue(*main, *notes)
        if len(whole) <= limit:
            units.append((number, label, whole))
            continue
        parts = _split_block(last, max(limit - len(head) - len(tail) - 4, limit // 2))
        units.extend((number, label, _glue(head, part, tail)) for part in parts)  # every part keeps its introduction and its notes
    return _join_small(units, limit)


def chunk_document(markdown: str, source_document: str, max_chars: int = MAX_CHARS) -> list[Chunk]:
    """The chunks of one document, in reading order, numbered from 0."""
    if source_document not in SOURCE_DOCUMENTS:
        raise KnowledgeBaseError(f"unknown source_document {source_document!r}: it has to be one of {', '.join(SOURCE_DOCUMENTS)}")
    if max_chars < 1:
        raise KnowledgeBaseError("max_chars has to be a positive number")
    chunks: list[Chunk] = []
    for titles, lines in _sections(markdown.replace("\r\n", "\n").replace("\r", "\n")):
        heading = titles[-1] if titles else source_document
        trail = " > ".join(titles)
        units = _cut(lines, max_chars)
        several = len({number for number, _, _ in units}) > 1
        for _, label, body in units:
            section = label if several and label else heading
            chunks.append(Chunk(source_document, section, len(chunks), f"{trail}\n\n{body}" if trail else body))
    return chunks


def prepare_chunks(folder: str | Path = KNOWLEDGE_BASE, max_chars: int = MAX_CHARS) -> list[Chunk]:
    """The chunks of the FOUR source documents of ``folder``. It stops, saying why, if one is missing or yields fewer than the chunks asked for."""
    folder = Path(folder)
    missing = [file_name(source) for source in SOURCE_DOCUMENTS if not (folder / file_name(source)).is_file()]
    if missing:
        raise KnowledgeBaseError(f"missing source documents in {folder}: {', '.join(missing)}")
    chunks: list[Chunk] = []
    for source in SOURCE_DOCUMENTS:
        try:
            markdown = (folder / file_name(source)).read_text(encoding="utf-8-sig")
        except UnicodeDecodeError:
            raise KnowledgeBaseError(f"{file_name(source)} is not UTF-8 text: save it with the UTF-8 encoding") from None
        made = chunk_document(markdown, source, max_chars)
        if len(made) < MIN_CHUNKS_PER_DOCUMENT:
            raise KnowledgeBaseError(f"{file_name(source)} gives {len(made)} chunks and at least {MIN_CHUNKS_PER_DOCUMENT} are required")
        chunks.extend(made)
    return chunks


def chunk_statistics(chunks: Sequence[Chunk]) -> list[dict]:
    """How many chunks each document gives and how long they are (characters of the text that is embedded, with its titles)."""
    out = []
    for source in dict.fromkeys(chunk.source_document for chunk in chunks):
        sizes = sorted(len(chunk.text) for chunk in chunks if chunk.source_document == source)
        out.append({"source_document": source, "chunks": len(sizes), "min_chars": sizes[0], "median_chars": int(statistics.median(sizes)), "max_chars": sizes[-1]})
    return out


# ================================================================ the API of the models (shared with the generation of the answers)


class _NoRedirects(urllib.request.HTTPRedirectHandler):
    """A redirect is refused: following it would send the key to an address nobody configured."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def _model_api_settings() -> tuple[str, str]:
    """``(base URL, key)`` from ``LLM_BASE_URL`` and ``LLM_API_KEY``. The key only travels encrypted (or to this same machine)."""
    base, key = os.environ.get("LLM_BASE_URL", "").strip().rstrip("/"), os.environ.get("LLM_API_KEY", "").strip()
    missing = [name for name, value in (("LLM_BASE_URL", base), ("LLM_API_KEY", key)) if not value]
    if missing:
        raise ModelApiError(f"{' and '.join(missing)} not set: the address and the key of your 4Geeks student access to the models go in services/api/.env")
    address = urllib.parse.urlsplit(base)
    local = address.hostname in ("localhost", "127.0.0.1", "::1")
    if not address.hostname or not (address.scheme == "https" or (address.scheme == "http" and local)):
        raise ModelApiError("LLM_BASE_URL has to be a https:// address (http:// only for this same machine): the key must not travel unprotected")
    return base, key


def _limit_wait(retry_after: str | None) -> float:
    """The seconds to wait that a 429 asks for (60 if it does not say), never more than ``MAX_LIMIT_WAIT_SECONDS``."""
    try:
        seconds = float(retry_after)
    except (TypeError, ValueError):
        seconds = 60.0
    return min(max(seconds, 1.0), MAX_LIMIT_WAIT_SECONDS) if math.isfinite(seconds) else 60.0


def patiently(call, *args, **kwargs):
    """``call(...)``, waiting out the request limit of the model service. For batch work and the terminal (indexing, evaluation, one question typed).

    The API never uses it: there a person is waiting, and it is better to say at once that it cannot answer right now.
    """
    for attempt in range(1, LIMIT_ATTEMPTS):
        try:
            return call(*args, **kwargs)
        except ModelApiError as problem:
            if problem.retry_after is None:
                raise
            print(f"The request limit of the model service is reached: waiting {problem.retry_after:.0f} s (try {attempt + 1} of {LIMIT_ATTEMPTS})", file=sys.stderr)
            time.sleep(problem.retry_after)
    return call(*args, **kwargs)


def call_model_api(path: str, body: dict | None = None) -> dict:
    """One call to the OpenAI-compatible API: a POST of ``body`` to ``LLM_BASE_URL/path`` (a GET without a body). Returns the decoded JSON.

    No error ever carries the key, nor what the server answered (a server may repeat in its message what it received).
    """
    base, key = _model_api_settings()
    headers = {"Authorization": f"Bearer {key}", "Accept": "application/json"}
    data = None
    if body is not None:
        headers["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    try:
        request = urllib.request.Request(f"{base}/{path}", data=data, headers=headers)
        with urllib.request.build_opener(_NoRedirects).open(request, timeout=MODEL_TIMEOUT_SECONDS) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as problem:
        hint = {401: ": check LLM_API_KEY", 403: ": this key may not use that model", 404: ": check LLM_BASE_URL and the model ID", 429: ": too many requests or no quota left"}
        wait = _limit_wait(problem.headers.get("Retry-After")) if problem.code == 429 else None
        raise ModelApiError(f"the model API answered HTTP {problem.code} to /{path}{hint.get(problem.code, '')}", retry_after=wait) from None
    except json.JSONDecodeError:
        raise ModelApiError(f"the model API answered something that is not JSON to /{path}: check LLM_BASE_URL") from None
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as problem:  # their text may repeat the address or a header: only the kind
        raise ModelApiError(f"the model API cannot be reached ({type(problem).__name__}) at /{path}: check LLM_BASE_URL and the connection") from None


def list_models() -> list[str]:
    """The model IDs the configured access offers (``GET /models`` of the compatible API), to choose the two the project needs."""
    answered = call_model_api("models")
    try:
        return sorted(str(item["id"]) for item in answered["data"])
    except (KeyError, TypeError):
        raise ModelApiError("the model API did not answer a list of models") from None


# ================================================================ 2. turn a text into a vector


def _embedding_model() -> str:
    """The ID of the embedding model, from ``EMBEDDING_MODEL_ID``. It has to be a model of its own: never the one that writes the answers."""
    model = os.environ.get("EMBEDDING_MODEL_ID", "").strip()
    if not model:
        raise EmbeddingNotAvailable("EMBEDDING_MODEL_ID is not set: it is the ID of the embedding model provided by 4Geeks (see services/api/.env.example)")
    if model.casefold() == os.environ.get("GENERATION_MODEL_ID", "").strip().casefold():
        raise EmbeddingNotAvailable("EMBEDDING_MODEL_ID and GENERATION_MODEL_ID are the same: the generation model must never be used for embeddings")
    return model


def _request_embedding(text: str, model: str) -> list[float]:
    """Ask the model for the vector of ``text``: the only part that depends on how the model is reached."""
    answered = call_model_api("embeddings", {"model": model, "input": text})
    try:
        return answered["data"][0]["embedding"]
    except (KeyError, IndexError, TypeError):
        raise EmbeddingNotAvailable("the embedding model did not answer in the expected form (data[0].embedding)") from None


def embed(text: str) -> list[float]:
    """The vector of ``text``. It is used for the chunks when indexing AND for the question of the user when searching: both must share one space."""
    if not isinstance(text, str) or not text.strip():
        raise KnowledgeBaseError("there is no text to turn into a vector")
    vector = _request_embedding(text, _embedding_model())
    numbers = isinstance(vector, (list, tuple)) and all(isinstance(value, (int, float)) and not isinstance(value, bool) for value in vector)
    if not numbers or not any(vector) or not all(math.isfinite(value) for value in vector):
        raise KnowledgeBaseError("the embedding model did not answer a usable vector (a list of numbers, not empty and not all zeros)")
    return [float(value) for value in vector]


# ================================================================ 3. store the vectors


def _vector_size(chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]]) -> int:
    if not chunks:
        raise KnowledgeBaseError("there is nothing to store")
    if len(vectors) != len(chunks):
        raise KnowledgeBaseError(f"{len(chunks)} chunks and {len(vectors)} vectors: there has to be one vector for each chunk")
    sizes = {len(vector) for vector in vectors}
    if len(sizes) != 1 or 0 in sizes:
        raise KnowledgeBaseError(f"all the vectors need the same size, bigger than zero; sizes found: {sorted(sizes)}")
    if any(not math.isfinite(value) for vector in vectors for value in vector) or any(not any(vector) for vector in vectors):
        raise KnowledgeBaseError("a vector has a value that is not a number, or is all zeros: the embedding failed")
    if len({chunk.id for chunk in chunks}) != len(chunks):
        raise KnowledgeBaseError("two chunks have the same document and chunk_index")
    return sizes.pop()


def ensure_collection(client, size: int, collection: str = COLLECTION) -> None:
    """Create the collection if it is not there. If it is, its vectors must be of this size: it is never deleted here."""
    from qdrant_client import models

    if not client.collection_exists(collection):
        client.create_collection(collection, vectors_config=models.VectorParams(size=size, distance=models.Distance.COSINE))
        return
    existing = client.get_collection(collection).config.params.vectors
    if existing.size != size or existing.distance != models.Distance.COSINE:
        raise KnowledgeBaseError(
            f"the collection {collection} holds vectors of size {existing.size} ({existing.distance.value}) and these are of size {size} (Cosine). "
            "If the embedding model changed, delete the collection on purpose and index again."
        )


def store_chunks(client, chunks: Sequence[Chunk], vectors: Sequence[Sequence[float]], collection: str = COLLECTION) -> int:
    """Write every chunk with its vector. Indexing again leaves no copies and no leftovers.

    The new points are written FIRST and only then the old ones of the same documents that no longer exist are removed: at no moment is the collection empty.
    Documents that are not among ``chunks`` are left as they are. Returns how many chunks were written.
    """
    from qdrant_client import models

    ensure_collection(client, _vector_size(chunks, vectors), collection)
    points = [models.PointStruct(id=chunk.id, vector=[float(v) for v in vector], payload=chunk.payload) for chunk, vector in zip(chunks, vectors, strict=True)]
    client.upsert(collection, points=points, wait=True)
    indexed = sorted({chunk.source_document for chunk in chunks})
    leftovers = models.Filter(
        must=[models.FieldCondition(key="company", match=models.MatchValue(value=COMPANY)),
              models.FieldCondition(key="source_document", match=models.MatchAny(any=indexed))],
        must_not=[models.HasIdCondition(has_id=[point.id for point in points])],
    )
    client.delete(collection, points_selector=models.FilterSelector(filter=leftovers), wait=True)
    return len(points)


# ================================================================ the whole indexing


def qdrant_client_from_settings():
    from qdrant_client import QdrantClient

    return QdrantClient(url=os.environ.get("QDRANT_URL", "").strip() or DEFAULT_QDRANT_URL)


def setup(folder: str | Path = KNOWLEDGE_BASE, client=None, collection: str = COLLECTION, recreate: bool = False) -> int:
    """Index the knowledge base: read and cut the documents of ``folder``, embed every chunk and store it. Returns how many chunks were written.

    Running it again leaves the same points (deterministic ids). Nothing in Qdrant changes until every chunk has its vector. With ``recreate`` the
    collection is deleted and built again.
    """
    chunks = prepare_chunks(folder)
    vectors = [patiently(embed, chunk.text) for chunk in chunks]
    _vector_size(chunks, vectors)  # checked before anything is deleted
    from qdrant_client.http.exceptions import ResponseHandlingException, UnexpectedResponse

    try:
        client = client if client is not None else qdrant_client_from_settings()
        if recreate and client.collection_exists(collection):
            client.delete_collection(collection)
        return store_chunks(client, chunks, vectors, collection)
    except (ResponseHandlingException, UnexpectedResponse) as problem:  # their text may carry the address of the server: only the kind is told
        raise KnowledgeBaseError(
            f"the vector database cannot answer ({type(problem).__name__}): is Qdrant running at QDRANT_URL? Start it with: docker compose up -d qdrant"
        ) from problem


def main(argv: list[str] | None = None) -> int:
    import argparse

    parser = argparse.ArgumentParser(description="Index Nexova's knowledge base in Qdrant.")
    parser.add_argument("--folder", default=str(KNOWLEDGE_BASE), help="folder with the four source documents (default: docs/company-knowledge-base)")
    parser.add_argument("--recreate", action="store_true", help="delete the collection and build it again (needed if the embedding model changes)")
    parser.add_argument("--stats", action="store_true", help="only say how many chunks each document gives and their size: no model and no Qdrant needed")
    parser.add_argument("--list-models", action="store_true", help="only list the model IDs that LLM_BASE_URL and LLM_API_KEY give access to")
    arguments = parser.parse_args(argv)
    try:
        if arguments.list_models:
            print("\n".join(list_models()) or "the access lists no model")
            return 0
        if arguments.stats:
            rows = chunk_statistics(prepare_chunks(arguments.folder))  # everything is read first: an error never comes after half a table
            print(f"{'source_document':<22}{'chunks':>7}{'min':>7}{'median':>8}{'max':>7}   (characters of the embedded text)")
            for row in rows:
                print(f"{row['source_document']:<22}{row['chunks']:>7}{row['min_chars']:>7}{row['median_chars']:>8}{row['max_chars']:>7}")
            return 0
        written = setup(arguments.folder, recreate=arguments.recreate)
    except KnowledgeBaseError as problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    print(f"{written} chunks indexed in the collection {COLLECTION}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
