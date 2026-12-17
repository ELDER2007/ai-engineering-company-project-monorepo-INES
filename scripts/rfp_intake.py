"""Command line helpers of the RFP intake (they are not an API). Run from the root of the repository.

Analyse one PDF and print the result, without any database (it spends real model requests)::

    uv run --project services/api --env-file services/api/.env python scripts/rfp_intake.py smoke path/to/rfp.pdf

Analyse a stored ticket again, for example after a model error (uses ``DATABASE_URL`` of ``services/api/.env``)::

    uv run --project services/api python scripts/rfp_intake.py reprocess <ticket_id>

Write and evaluate the proposal sections (part 2) of a ticket whose analysis is complete, and print the handoff to part 3
(uses ``DATABASE_URL`` of ``services/api/.env`` and spends real model requests)::

    uv run --project services/api python scripts/rfp_intake.py draft <ticket_id>

Download the nltk data the readability scores need (once per machine)::

    uv run --project services/api python scripts/rfp_intake.py setup
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.append(str(ROOT))


def smoke(pdf: Path) -> int:
    from data.pipelines.rfp_intake import llm
    from data.pipelines.rfp_intake.convert import ConversionError
    from data.pipelines.rfp_intake.graph import build_graph

    try:
        state = build_graph(llm.complete).invoke({"pdf_path": str(pdf)})
    except (ConversionError, llm.ModelError) as problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    result = {"classification": state["classification"].model_dump(), "readability": state["readability"]}
    if state["classification"].is_rfp:
        result["metadata"] = state["metadata"].model_dump()
        result["departments"] = {name: aspects.model_dump() for name, aspects in state["sections"].items()}
        result["overview"] = state["overview"]
        result["sales_requests"] = [request.model_dump() for request in state["sales_requests"]]
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


def reprocess(ticket_id: str) -> int:
    sys.path.insert(0, str(ROOT / "services" / "api"))
    from data.pipelines.rfp_intake import interface
    from inventory.database import get_engine

    interface.init_tables(get_engine())
    status = interface.process_ticket(get_engine(), ticket_id)
    if status is None:
        print(f"ERROR: there is no ticket {ticket_id}", file=sys.stderr)
        return 1
    error = interface.get_ticket(get_engine(), ticket_id)["error"]
    print(f"{ticket_id}: {status}" + (f" ({error})" if error else ""))
    return 1 if error else 0


def draft(ticket_id: str) -> int:
    sys.path.insert(0, str(ROOT / "services" / "api"))
    from data.pipelines.rfp_intake import interface, response_interface
    from inventory.database import get_engine

    interface.init_tables(get_engine())
    try:
        if response_interface.claim_for_drafting(get_engine(), ticket_id) is None:
            print(f"ERROR: there is no ticket {ticket_id}", file=sys.stderr)
            return 1
    except response_interface.NotDraftable as problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    status = response_interface.process_drafting(get_engine(), ticket_id)
    error = interface.get_ticket(get_engine(), ticket_id)["error"]
    print(f"{ticket_id}: {status}" + (f" ({error})" if error else ""))
    result = response_interface.get_draft_handoff(get_engine(), ticket_id)
    if result:
        print(result.model_dump_json(indent=2))
    return 1 if error else 0


def setup() -> int:
    import nltk

    folder = Path.home() / "nltk_data"
    folder.mkdir(mode=0o700, exist_ok=True)  # nltk refuses data that other accounts can change
    return 0 if nltk.download("punkt_tab", download_dir=str(folder), quiet=True) else 1


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="RFP intake helpers.")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("smoke", help="analyse one PDF without a database").add_argument("pdf", type=Path)
    commands.add_parser("reprocess", help="analyse a stored ticket again").add_argument("ticket_id")
    commands.add_parser("draft", help="write and evaluate the proposal sections of a ticket").add_argument("ticket_id")
    commands.add_parser("setup", help="download the nltk data")
    arguments = parser.parse_args(argv)
    if arguments.command == "smoke":
        return smoke(arguments.pdf)
    if arguments.command == "reprocess":
        return reprocess(arguments.ticket_id)
    if arguments.command == "draft":
        return draft(arguments.ticket_id)
    return setup()


if __name__ == "__main__":
    sys.exit(main())
