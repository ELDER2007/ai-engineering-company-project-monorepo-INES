"""Run the graph, keeping a trace and a checkpoint of every run.

* The TRACE says which nodes ran, in which order, what each one produced, and where it failed.
* The CHECKPOINTS are the state of the graph saved after every step (LangGraph, in SQLite): a run can be inspected step by step, and one that failed can be
  resumed from where it stopped, without repeating the steps that had already finished.

A trace is a JSON file, one per run, so it can be looked at after the run; the checkpoints of all runs are in ``checkpoints.sqlite`` next to them.
Both stay on this machine (``AGENT_TRACE_DIR``, or ``DATA_DIR/agent/traces``,
or ``support_agent/traces``), outside git, readable by their owner only: they hold the question, which may carry data of a prospect. No key is ever in them.
"""

from __future__ import annotations

import json
import os
import re
import time
import uuid
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path

from langgraph.checkpoint.sqlite import SqliteSaver

from data.pipelines import rag as pipeline

from .graph import NODES, NodeOutputError, compile_graph

_RUN_ID = re.compile(r"^[0-9a-f]{32}$")
_FRAGMENT_FIELDS = ("source_document", "section", "chunk_index", "text")
_SOURCE_OF_NODE = {"lookup_tickets": "tickets", "lookup_inventory": "inventory", "retrieve": "rag"}
CHECKPOINTS_FILE = "checkpoints.sqlite"


class AgentRunError(RuntimeError):
    """A node failed. The trace says which one; ``run_id`` finds it. The message holds no internal detail."""

    def __init__(self, run_id: str, node: str | None, reason: str = ""):
        super().__init__(f"the agent could not finish this question (run {run_id})")
        self.run_id, self.node, self.reason = run_id, node, reason  # reason: safe to log (see _reason), not for the client


def trace_folder() -> Path:
    if os.environ.get("AGENT_TRACE_DIR"):
        return Path(os.environ["AGENT_TRACE_DIR"])
    if os.environ.get("DATA_DIR"):
        return Path(os.environ["DATA_DIR"]) / "agent" / "traces"
    return Path(__file__).resolve().parent / "traces"


def _shown(update: dict) -> dict:
    """What a node produced, as it is kept: of each fragment, where it comes from and its text."""
    shown = dict(update)
    if "context" in shown:
        shown["context"] = [{key: item.get(key) for key in _FRAGMENT_FIELDS} for item in shown["context"]]
    return shown


def _reason(problem: BaseException) -> str:
    """The messages of our own errors are written to be safe (no key, no answer of a server); of any other error only its kind is kept."""
    safe = isinstance(problem, (pipeline.KnowledgeBaseError, NodeOutputError))
    return f"{type(problem).__name__}: {problem}" if safe else type(problem).__name__


def _write(folder: Path, trace: dict) -> None:
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    target = folder / f"{trace['run_id']}.json"
    temporary = target.with_suffix(".tmp")
    with open(os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w", encoding="utf-8") as handle:
        json.dump(trace, handle, ensure_ascii=False, indent=2)
    os.replace(temporary, target)


def read_trace(run_id: str, folder: Path | None = None) -> dict:
    if not _RUN_ID.match(run_id):
        raise ValueError("a run id is 32 hexadecimal characters")
    return json.loads((Path(folder or trace_folder()) / f"{run_id}.json").read_text(encoding="utf-8"))


@contextmanager
def _agent(folder: Path, specs: dict):
    """The graph, compiled with the checkpoints of ``folder``."""
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    database = folder / CHECKPOINTS_FILE
    os.close(os.open(database, os.O_WRONLY | os.O_CREAT, 0o600))  # created for its owner only before SQLite writes in it
    with SqliteSaver.from_conn_string(str(database)) as saver:
        yield compile_graph(specs=specs, checkpointer=saver)


def _config(run_id: str) -> dict:
    if not _RUN_ID.match(run_id):
        raise ValueError("a run id is 32 hexadecimal characters")
    return {"configurable": {"thread_id": run_id}}


def _settings() -> dict:
    """What the run was made with, to explain its answer later. Model IDs and the threshold: never the address or the key."""
    try:
        threshold = pipeline.min_score_setting()
    except pipeline.KnowledgeBaseError:
        threshold = None
    return {"min_score": threshold, "embedding_model": os.environ.get("EMBEDDING_MODEL_ID"), "generation_model": os.environ.get("GENERATION_MODEL_ID")}


def _execute(graph, start: dict | None, trace: dict, folder: Path) -> dict:
    """Run the graph from ``start`` (``None``: from the last checkpoint), noting every node in ``trace``, which is saved whatever happens."""
    config = _config(trace["run_id"])
    started: dict[str, float] = {}
    running = None
    trace.update(status="failed", answer=None, error=None, settings=_settings())
    try:
        # durability="sync": the checkpoint of a step is on disk before the next one starts
        for event in graph.stream(start, config, stream_mode="tasks", durability="sync"):
            if "result" not in event:  # a node is about to run
                running = event["name"]
                started[event["id"]] = time.perf_counter()
                continue
            problem = event.get("error")
            update = {} if problem else dict(event["result"])
            trace["steps"].append({
                "order": len(trace["steps"]) + 1, "node": event["name"], "seconds": round(time.perf_counter() - started.pop(event["id"]), 3),
                "produced": _shown(update), "error": None if problem is None else (_reason(problem) if isinstance(problem, BaseException) else str(type(problem).__name__)),
            })
        state = graph.get_state(config).values
    except Exception as problem:  # the trace is kept first, whatever happened
        last = trace["steps"][-1] if trace["steps"] else None
        if started or last is None or last["node"] != running:  # the node that failed has not been noted yet
            trace["steps"].append({"order": len(trace["steps"]) + 1, "node": running, "seconds": None, "produced": {}, "error": _reason(problem)})
        else:
            last["error"] = _reason(problem)
        trace["error"] = _reason(problem)
        _write(folder, trace)
        raise AgentRunError(trace["run_id"], running, trace["error"]) from problem
    trace["answer"], trace["error"] = state.get("answer"), state.get("error")
    ran = [step["node"] for step in trace["steps"]]
    trace["sources_used"] = list(dict.fromkeys(_SOURCE_OF_NODE[node] for node in ran if node in _SOURCE_OF_NODE))  # in the order consulted
    fell_back = any(node.endswith("_fallback") for node in ran) and not set(ran) & {"generate_answer"}
    trace["status"] = ("rejected" if state.get("error") else "fallback" if fell_back
                       else "no_information" if trace["sources_used"] == ["rag"] and "no_information" in ran else "answered")
    _write(folder, trace)
    return trace


def run_agent(question: str, specs: dict = NODES, folder: Path | None = None, user: str = "", staff: bool = False) -> dict:
    """Answer ``question`` with the graph, for ``user`` (without one there is no memory; with one, only if ``staff``). Returns the trace (``run_id``, ``status``, ``steps``, ``answer``, ``error``), already saved.

    ``status`` is ``answered``, ``no_information``, ``fallback`` (a tool had no data and nothing else answered), ``rejected`` (empty question) or ``failed``;
    when a node fails ``AgentRunError`` is raised after the trace is saved. ``sources_used`` says which sources were consulted, in order.
    """
    folder = Path(folder) if folder is not None else trace_folder()
    trace = {"run_id": uuid.uuid4().hex, "started_at": datetime.now(timezone.utc).isoformat(), "resumed_at": [], "question": question, "steps": []}
    with _agent(folder, specs) as graph:
        return _execute(graph, {"question": question, **({"user": user} if user else {}), **({"staff": True} if user and staff else {})}, trace, folder)


def resume_agent(run_id: str, specs: dict = NODES, folder: Path | None = None) -> dict:
    """Go on with a run that did not finish, from its last checkpoint: the nodes that had finished are not run again."""
    folder = Path(folder) if folder is not None else trace_folder()
    config = _config(run_id)
    trace = read_trace(run_id, folder)
    with _agent(folder, specs) as graph:
        if not graph.get_state(config).next:
            raise ValueError("that run has nothing left to do (or has no checkpoint)")
        trace["resumed_at"].append(datetime.now(timezone.utc).isoformat())
        return _execute(graph, None, trace, folder)


def checkpoints(run_id: str, folder: Path | None = None) -> list[dict]:
    """The state saved at every step of a run, the oldest first: what it held and which node came next."""
    folder = Path(folder) if folder is not None else trace_folder()
    config = _config(run_id)
    with _agent(folder, NODES) as graph:
        saved = list(graph.get_state_history(config))
    if not saved:
        raise ValueError("there are no checkpoints for that run")
    return [{"step": item.metadata.get("step"), "saved_at": item.created_at, "next": list(item.next), "state": _shown(item.values)} for item in reversed(saved)]
