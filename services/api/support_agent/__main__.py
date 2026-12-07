"""From services/api, with the settings of the RAG in ``.env`` and the knowledge base indexed::

    uv run --env-file .env python -m support_agent "¿Cuánto cuesta un programa de formación de 8 semanas?"
    uv run python -m support_agent --show <run id>           # the trace
    uv run python -m support_agent --memory                  # what is remembered and the record of every proposal
    uv run python -m support_agent --forget <memory id> --user ana    # take out a fact that turned out to be false (it stays on record)
    uv run python -m support_agent --assign-client "Logify GmbH" --user <user id>    # which company a customer's account belongs to (the guardrails need it)
    uv run python -m support_agent --accounts                # which companies have a user linked (never the ids' data, only company names)
    uv run python -m support_agent --guardrails [--since-days 7]    # how many times each guardrail was activated, by kind (never the text of anything)
    uv run python -m support_agent --checkpoints <run id>    # the state saved at every step
    uv run --env-file .env python -m support_agent --resume <run id>    # go on with a run that failed
"""

from __future__ import annotations

import argparse
import json
import sys

from .guardrails import accounts, events
from .memory import store
from .trace import AgentRunError, checkpoints, read_trace, resume_agent, run_agent, trace_folder


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m support_agent", description="Ask Nexova's support agent one question, or look at a past run.")
    wanted = parser.add_mutually_exclusive_group(required=True)
    wanted.add_argument("question", nargs="?", help="what a salesperson would ask")
    wanted.add_argument("--show", metavar="RUN_ID", help="print the trace of a past run")
    wanted.add_argument("--checkpoints", metavar="RUN_ID", help="print the state saved at every step of a run")
    wanted.add_argument("--resume", metavar="RUN_ID", help="go on with a run that failed, from its last checkpoint")
    wanted.add_argument("--memory", action="store_true", help="print the approved memories and the record of every proposal")
    wanted.add_argument("--forget", metavar="MEMORY_ID", help="withdraw a fact from the memory; needs --user, who is recorded")
    wanted.add_argument("--assign-client", metavar="COMPANY", help="link --user to this client company: that account sees only its tickets and answers")
    wanted.add_argument("--guardrails", action="store_true", help="print how many times each guardrail was activated, by kind of failure")
    wanted.add_argument("--accounts", action="store_true", help="print the client companies that have a user linked")
    parser.add_argument("--since-days", type=int, default=None, metavar="N", help="with --guardrails: only the last N days")
    parser.add_argument("--user", default="", help="who asks: turns the memory on and records who approved what (without it there is no memory)")
    arguments = parser.parse_args(argv)
    if arguments.forget:
        if not arguments.user or not store.withdraw(arguments.forget, arguments.user):
            print("ERROR: say who you are with --user and give the id of a fact that is in the memory (see --memory)", file=sys.stderr)
            return 1
        print("withdrawn")
        return 0
    if arguments.assign_client:
        try:
            accounts.assign(arguments.user, arguments.assign_client)
        except ValueError as problem:
            print(f"ERROR: say which account with --user, and a company of 1 to 120 characters ({problem})", file=sys.stderr)
            return 1
        print(f"linked to {' '.join(arguments.assign_client.split())}")
        return 0
    if arguments.guardrails:
        print(json.dumps(events.summary(arguments.since_days), ensure_ascii=False, indent=2))
        return 0
    if arguments.accounts:
        print(json.dumps({"client_companies": accounts.known_clients()}, ensure_ascii=False, indent=2))
        return 0
    if arguments.memory:
        print(json.dumps({"memories": store.memories(), "proposals": store.history(), "removals": store.removals()}, ensure_ascii=False, indent=2))
        return 0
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
        trace = resume_agent(arguments.resume) if arguments.resume else run_agent(arguments.question, user=arguments.user, staff=bool(arguments.user))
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
