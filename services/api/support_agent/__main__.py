"""From services/api, with the settings of the RAG in ``.env`` and the knowledge base indexed::

    uv run --env-file .env python -m support_agent "¿Cuánto cuesta un programa de formación de 8 semanas?"
    uv run python -m support_agent --show <run id>           # the trace
    uv run python -m support_agent --checkpoints <run id>    # the state saved at every step
    uv run --env-file .env python -m support_agent --resume <run id>    # go on with a run that failed
"""

from __future__ import annotations

import argparse
import json
import sys

from .trace import AgentRunError, checkpoints, read_trace, resume_agent, run_agent, trace_folder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m support_agent", description="Ask Nexova's support agent one question, or look at a past run.")
    wanted = parser.add_mutually_exclusive_group(required=True)
    wanted.add_argument("question", nargs="?", help="what a salesperson would ask")
    wanted.add_argument("--show", metavar="RUN_ID", help="print the trace of a past run")
    wanted.add_argument("--checkpoints", metavar="RUN_ID", help="print the state saved at every step of a run")
    wanted.add_argument("--resume", metavar="RUN_ID", help="go on with a run that failed, from its last checkpoint")
    arguments = parser.parse_args(argv)
    looked_up = arguments.show or arguments.checkpoints
    if looked_up:
        try:
            shown = read_trace(looked_up) if arguments.show else checkpoints(looked_up)
        except (OSError, ValueError) as problem:
            print(f"ERROR: that run cannot be read ({type(problem).__name__})", file=sys.stderr)
            return 1
        print(json.dumps(shown, ensure_ascii=False, indent=2))
        return 0
    try:
        trace = resume_agent(arguments.resume) if arguments.resume else run_agent(arguments.question)
    except (OSError, ValueError) as problem:  # nothing to resume
        print(f"ERROR: that run cannot be resumed: {problem}", file=sys.stderr)
        return 1
    except AgentRunError as problem:
        print(f"ERROR: {problem}. Trace: {trace_folder() / (problem.run_id + '.json')}", file=sys.stderr)
        return 1
    print(trace["answer"] or trace["error"])
    print(f"\nnodes: {' -> '.join(step['node'] for step in trace['steps'])}\ntrace: {trace_folder() / (trace['run_id'] + '.json')}", file=sys.stderr)
    return 0 if trace["answer"] else 1


if __name__ == "__main__":
    sys.exit(main())
