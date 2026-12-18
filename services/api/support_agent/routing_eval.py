"""Compare how well the rules and the LLM classifier choose the source, on the questions of ``tests/pipelines/agent_routing_cases.json``.

It only routes: no tool is called and no answer is written. From ``services/api``::

    uv run python -m support_agent.routing_eval                      # the rules: free
    uv run --env-file .env python -m support_agent.routing_eval --llm   # also the classifier: one model request per question
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections.abc import Callable
from pathlib import Path

from data.process import rag as knowledge

from . import llm_router, routing

CASES = Path(__file__).resolve().parents[3] / "tests" / "pipelines" / "agent_routing_cases.json"


def measure(cases: list[dict], route: Callable[[str], list[str]]) -> dict:
    """Hits per kind of question, and the questions that went elsewhere. A question is right only with exactly the expected sources."""
    kinds: dict[str, list[int]] = {}
    wrong = []
    for case in cases:
        got = route(case["question"])
        right = set(got) == set(case["sources"])
        count = kinds.setdefault(case["kind"], [0, 0])
        count[0] += right
        count[1] += 1
        if not right:
            wrong.append({"question": case["question"], "expected": case["sources"], "got": got})
    return {"hits": sum(hits for hits, _ in kinds.values()), "total": len(cases), "kinds": kinds, "wrong": wrong}


def _ask_model(question: str, wait=time.sleep) -> list[str]:
    for attempt in range(3):
        try:
            decision = llm_router.classify(question)
        except knowledge.ModelApiError as problem:
            if "HTTP 429" not in str(problem) or attempt == 2:
                raise  # no fallback here: a figure measured partly with the rules would be false
            print("   request limit reached: waiting 60 s", file=sys.stderr)
            wait(60)
            continue
        except ValueError:
            return ["(respuesta no válida)"]
        wait(1.6)  # the service admits 40 requests a minute
        return llm_router.as_plan(question, decision)[0]
    raise AssertionError("unreachable")


def _show(name: str, report: dict) -> None:
    print(f"\n{name}: {report['hits']} de {report['total']}")
    for kind, (hits, total) in report["kinds"].items():
        print(f"  {kind:<9} {hits} de {total}")
    for item in report["wrong"]:
        print(f"  MAL  {item['question']}\n       esperado {item['expected']}, fue a {item['got']}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m support_agent.routing_eval", description="Compare the rules and the LLM classifier.")
    parser.add_argument("--llm", action="store_true", help="also measure the classifier (spends one model request per question)")
    arguments = parser.parse_args(argv)
    cases = json.loads(CASES.read_text(encoding="utf-8"))["cases"]
    _show("Reglas", measure(cases, lambda question: routing.plan(question)[0]))
    if arguments.llm:
        try:
            _show("Clasificador LLM", measure(cases, _ask_model))
        except knowledge.KnowledgeBaseError as problem:
            print(f"ERROR: {problem}", file=sys.stderr)
            return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
