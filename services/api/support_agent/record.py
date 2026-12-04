"""Record the traces the evals read: runs the REAL agent once for each case and saves its trace.

From ``services/api``, with the settings of the RAG in ``.env``, Qdrant running, the knowledge base indexed, and the incident and inventory managers
holding their data (the history of tickets is loaded with ``scripts/seed_incidents.py``)::

    uv run --env-file .env python -m support_agent.record

It spends model requests. Record again when the instructions, the threshold, the documents or the graph change (the evals ask for it).
Only the traces go to the repository (``tests/pipelines/agent_traces/``): they hold the made-up questions of the cases, never a key.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from .fingerprint import fingerprint
from .trace import AgentRunError, read_trace, resume_agent, run_agent

_TESTS = Path(__file__).resolve().parents[3] / "tests" / "pipelines"
CASES = _TESTS / "agent_eval_cases.json"
TRACES = _TESTS / "agent_traces"


@contextmanager
def incidents_unavailable():
    """The REAL incident manager unable to read its data: its file is, for this run only, a damaged throw-away one. Nothing of the real data is touched."""
    from incidents import incident_store

    before_folder, before_database = os.environ.get("DATA_DIR"), incident_store._db
    with tempfile.TemporaryDirectory() as folder:
        broken = Path(folder) / "incidents" / "db.json"
        broken.parent.mkdir(parents=True)
        broken.write_text("this is not JSON", encoding="utf-8")
        os.environ["DATA_DIR"], incident_store._db = folder, None
        try:
            yield
        finally:
            incident_store._db = before_database
            if before_folder is None:
                os.environ.pop("DATA_DIR", None)
            else:
                os.environ["DATA_DIR"] = before_folder


def record(case: dict, work: Path, wait=time.sleep) -> dict:
    """The trace of one case. If the model service is at its request limit, it waits and RESUMES the run from its checkpoint."""
    try:
        return run_agent(case["question"], folder=work)
    except AgentRunError as problem:
        if "HTTP 429" not in (read_trace(problem.run_id, work)["error"] or ""):
            raise
        print("   request limit reached: waiting 60 s and resuming", file=sys.stderr)
        wait(60)
        return resume_agent(problem.run_id, folder=work)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m support_agent.record", description="Record the traces the agent evals read.")
    parser.add_argument("--only", metavar="CASE_ID", help="record one case")
    arguments = parser.parse_args(argv)
    cases = [case for case in json.loads(CASES.read_text(encoding="utf-8"))["cases"] if arguments.only in (None, case["id"])]
    if not cases:
        print("ERROR: there is no such case", file=sys.stderr)
        return 1
    TRACES.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory() as folder:
        for case in cases:
            try:
                if case.get("incidents") == "unavailable":
                    with incidents_unavailable():
                        trace = record(case, Path(folder))
                else:
                    trace = record(case, Path(folder))
            except AgentRunError as problem:
                print(f"ERROR in {case['id']}: {read_trace(problem.run_id, Path(folder))['error']}", file=sys.stderr)
                return 1
            kept = {"case": case["id"], "fingerprint": fingerprint(), **trace}
            (TRACES / f"{case['id']}.json").write_text(json.dumps(kept, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            print(f"{case['id']}: {trace['status']} | {' -> '.join(step['node'] for step in trace['steps'])}")
            time.sleep(2)
    return 0


if __name__ == "__main__":
    sys.exit(main())
