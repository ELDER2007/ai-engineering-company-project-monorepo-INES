"""Evaluation of the search of Nexova's knowledge base: Recall@3 on ``data/eval/test-queries.json``.

Recall@3 (section 4 of ``Nexova-RAG.md``): in at least 80 % of the test questions, the CORRECT chunk is among the first 3 results.

**The test set** (section 5 of the briefing and phase 5b of the statement)::

    {"queries": [{"id": "q01",
                  "question": "what a salesperson would ask",
                  "source_document": "service-lines | pricing-model | hiring-process-sla | objection-handling",
                  "expected_text": "a sentence COPIED from that document: the chunk that holds it is the correct one",
                  "objection": false}]}

At least 8 questions, all four documents, and at least two real sales objections (``"objection": true``) taken from the objection-handling document.

**Why the correct chunk is named by a sentence** and not by its number: the numbers change when the way of cutting changes; the sentence does not. So that
this cannot inflate the figure, every sentence must be in the documents, be at least ``MIN_EXPECTED_CHARS`` long and point to ONE section only.

**How it is measured:** with the real ``retrieve()`` asking for 3 results and NO threshold (``min_score=-1``, the lowest similarity there is), because
Recall@3 judges the ORDER of the search. If a threshold is set, a second figure says how many correct chunks also get through it: that is what the
assistant really receives.

From the root of the repository, once the knowledge base is indexed::

    uv run --project services/api --env-file services/api/.env python -m data.pipelines.rag_eval
"""

from __future__ import annotations

import json
import re
import sys
from collections.abc import Callable
from pathlib import Path

from data.pipelines import rag as pipeline
from data.process import rag as knowledge

REPO = Path(__file__).resolve().parents[2]
TEST_QUERIES = REPO / "data" / "eval" / "test-queries.json"
TOP_K = 3
TARGET_PERCENT = 80
MIN_QUERIES = 8
MIN_OBJECTIONS = 2
OBJECTIONS_DOCUMENT = "objection-handling"
MIN_EXPECTED_CHARS = 20  # a short piece such as "22 %" would be "found" in many places and make any search look good
NO_THRESHOLD = -1.0  # the lowest cosine similarity: nothing is dropped
_FIELDS = ("id", "question", "source_document", "expected_text")


def _normal(text: str) -> str:
    """The same text whatever its line breaks, spaces, capitals or Markdown emphasis."""
    return re.sub(r"\s+", " ", re.sub(r"[*`]+", "", text)).strip().casefold()


def load_queries(path: str | Path = TEST_QUERIES) -> list[dict]:
    """The questions of the test set, after checking everything the statement asks of it. All the problems are told at once."""
    path = Path(path)
    if not path.is_file():
        raise knowledge.KnowledgeBaseError(f"{path} does not exist: the test questions have to be written from the four source documents")
    try:
        content = json.loads(path.read_text(encoding="utf-8-sig"))
    except UnicodeDecodeError:
        raise knowledge.KnowledgeBaseError(f"{path.name} is not UTF-8 text: save it with the UTF-8 encoding") from None
    except json.JSONDecodeError as problem:
        raise knowledge.KnowledgeBaseError(f"{path.name} is not valid JSON: {problem}") from None
    queries = content.get("queries") if isinstance(content, dict) else None
    if not isinstance(queries, list) or any(not isinstance(item, dict) for item in queries):
        raise knowledge.KnowledgeBaseError(f'{path.name} has to be an object with a list "queries" of objects')
    problems = []
    for position, item in enumerate(queries, start=1):
        name = item.get("id") or f"number {position}"
        missing = [field for field in _FIELDS if not isinstance(item.get(field), str) or not item[field].strip()]
        if missing:
            problems.append(f"question {name}: missing {', '.join(missing)}")
            continue
        if item["source_document"] not in knowledge.SOURCE_DOCUMENTS:
            problems.append(f"question {name}: unknown source_document {item['source_document']!r}")
        if len(_normal(item["expected_text"])) < MIN_EXPECTED_CHARS:
            problems.append(f"question {name}: expected_text is shorter than {MIN_EXPECTED_CHARS} characters, too little to name one chunk")
        if not isinstance(item.get("objection", False), bool):
            problems.append(f"question {name}: objection has to be true or false")
        if item.get("objection") is True and item["source_document"] != OBJECTIONS_DOCUMENT:
            problems.append(f"question {name}: a sales objection comes from {OBJECTIONS_DOCUMENT}")
    if len(queries) < MIN_QUERIES:
        problems.append(f"there are {len(queries)} questions and at least {MIN_QUERIES} are required")
    for field in ("id", "question"):
        values = [_normal(str(item.get(field, ""))) for item in queries]
        if len(set(values)) != len(values):
            problems.append(f"two questions have the same {field}")
    covered = {item.get("source_document") for item in queries}
    uncovered = [source for source in knowledge.SOURCE_DOCUMENTS if source not in covered]
    if uncovered:
        problems.append(f"no question covers: {', '.join(uncovered)}")
    objections = sum(item.get("objection") is True and item.get("source_document") == OBJECTIONS_DOCUMENT for item in queries)
    if objections < MIN_OBJECTIONS:
        problems.append(f'{objections} questions are marked as sales objections ("objection": true) and at least {MIN_OBJECTIONS} are required')
    if problems:
        raise knowledge.KnowledgeBaseError("the test set is not valid:\n  - " + "\n  - ".join(problems))
    return queries


def _is_correct(payload: dict, query: dict) -> bool:
    return payload["source_document"] == query["source_document"] and _normal(query["expected_text"]) in _normal(payload["text"])


def check_against_documents(queries: list[dict], chunks: list[knowledge.Chunk]) -> None:
    """Every expected sentence has to be in its document, in ONE section: otherwise "the correct chunk" would mean nothing."""
    problems = []
    for query in queries:
        sections = {chunk.section for chunk in chunks if _is_correct(chunk.payload, query)}
        if not sections:
            problems.append(f"question {query['id']}: its expected_text is in no chunk of {query['source_document']}")
        elif len(sections) > 1:
            problems.append(f"question {query['id']}: its expected_text is in {len(sections)} sections ({', '.join(sorted(sections))}): choose a sentence of one only")
    if problems:
        raise knowledge.KnowledgeBaseError("the test set does not match the documents:\n  - " + "\n  - ".join(problems))


def evaluate(queries: list[dict], search: Callable[[str], list[dict]]) -> dict:
    """Recall@3 of ``search`` (a question in, payloads out, the closest first). Only its first 3 results count."""
    results = []
    for query in queries:
        found = search(query["question"])[:TOP_K]
        rank = next((position for position, payload in enumerate(found, start=1) if _is_correct(payload, query)), None)
        results.append({
            "id": query["id"], "question": query["question"], "source_document": query["source_document"], "rank": rank,
            "found": [f"{payload['source_document']}#{payload['chunk_index']}" for payload in found],
        })
    hits = sum(item["rank"] is not None for item in results)
    return {
        "metric": f"recall@{TOP_K}", "questions": len(results), "hits": hits, "recall_percent": 100 * hits / len(results),
        "target_percent": TARGET_PERCENT, "passed": 100 * hits >= TARGET_PERCENT * len(results),  # whole numbers: exactly 80 % passes
        "results": results,
    }


def measure(queries_path: str | Path = TEST_QUERIES, folder: str | Path = knowledge.KNOWLEDGE_BASE) -> dict:
    """Recall@3 of the real search over the indexed knowledge base, after checking the test set against the documents."""
    queries = load_queries(queries_path)
    check_against_documents(queries, knowledge.prepare_chunks(folder))
    report = evaluate(queries, lambda question: knowledge.patiently(pipeline.retrieve, question, k=TOP_K, min_score=NO_THRESHOLD))
    try:
        threshold = pipeline.min_score_setting()
    except knowledge.KnowledgeBaseError:
        report["with_threshold"] = None  # not chosen yet
    else:
        filtered = evaluate(queries, lambda question: knowledge.patiently(pipeline.retrieve, question, k=TOP_K, min_score=threshold))
        report["with_threshold"] = {"min_score": threshold, "hits": filtered["hits"], "recall_percent": filtered["recall_percent"], "passed": filtered["passed"]}
    return report


def describe(report: dict) -> str:
    lines = [f"{'question':<10}{'correct at':<12}first {TOP_K} results"]
    for item in report["results"]:
        place = "NOT FOUND" if item["rank"] is None else f"place {item['rank']}"
        lines.append(f"{item['id']:<10}{place:<12}{', '.join(item['found']) or '(nothing)'}   <- {item['question']}")
    lines.append(f"Recall@{TOP_K}: {report['hits']} of {report['questions']} = {report['recall_percent']:.1f} % | target {report['target_percent']} % | "
                 f"{'REACHED' if report['passed'] else 'NOT REACHED'}")
    filtered = report.get("with_threshold")
    lines.append("With a threshold: not chosen yet." if filtered is None else
                 f"With the threshold {filtered['min_score']}: {filtered['hits']} of {report['questions']} = {filtered['recall_percent']:.1f} % of the correct chunks get through.")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    """Exit code 0: the target is reached. 1: it is not. 2: it could not be measured."""
    import argparse

    parser = argparse.ArgumentParser(description="Measure Recall@3 of Nexova's knowledge base.")
    parser.add_argument("--queries", default=str(TEST_QUERIES), help="the test set (default: data/eval/test-queries.json)")
    parser.add_argument("--folder", default=str(knowledge.KNOWLEDGE_BASE), help="the source documents (default: docs/company-knowledge-base)")
    parser.add_argument("--output", help="also write the figures to this JSON file")
    arguments = parser.parse_args(argv)
    try:
        report = measure(arguments.queries, arguments.folder)
    except knowledge.KnowledgeBaseError as problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 2
    print(describe(report))
    if arguments.output:
        try:
            Path(arguments.output).parent.mkdir(parents=True, exist_ok=True)
            Path(arguments.output).write_text(json.dumps(report, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        except OSError as problem:
            print(f"ERROR: the figures could not be written to {arguments.output}: {problem.strerror}", file=sys.stderr)
            return 2
    return 0 if report["passed"] else 1


if __name__ == "__main__":
    sys.exit(main())
