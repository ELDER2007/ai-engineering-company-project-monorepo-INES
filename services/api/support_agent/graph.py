"""The graph: which node follows which, decided by conditions on the state, and compiled before anything runs.

::

    START -> receive_question --(empty)--> END
                   |
              guard_input --(refused: injection, secrets, contract, another company, off topic)--> END
                   |--(small talk, a general question)--> chat_reply --> guard_output --> END
                   |--(a proposal is waiting)--> resolve_proposal --(yes, no, edit)--> guard_output, or on to choose_sources
                   |
             choose_sources --> lookup_tickets --(no data)--> ticket_fallback
                   |                  |
                   |            lookup_inventory --(no data)--> inventory_fallback
                   |                  |
                   +----------->  retrieve --> generate_answer | no_information
                                      |
                               compose_answer (only when a tool was used) -> guard_output -> END

With a signed-in customer the guardrails (``guardrails/``) are on: ``guard_input`` classifies the message before anything runs and ``guard_output`` reads the answer
before it leaves; tickets and documents are limited to the customer's company and to what is made for customers. Without a user both do nothing.

With a signed-in user there is also memory (``memory/``): a message that states something goes to ``assess_statement``, and whatever has to be said about the
memory is added at the end by ``memory_notes``. Without one the graph is the same as before.

Each source is visited only if ``choose_sources`` asked for it, in this order: tickets, inventory, knowledge base.

``compile_graph()`` fails, at build time, on structural mistakes. LangGraph already refuses an edge to a node that does not exist and a graph with no entry,
but it compiles without complaint a node nobody reaches, a node with no way out and a node that writes a field the state does not have: those are checked here.
``GRAPH`` is compiled when this module is imported, so a broken graph stops the program when it starts, not in the middle of a question.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from langgraph.graph import END, START, StateGraph

from . import nodes
from .state import FIELD_TYPES, AgentState


class GraphStructureError(ValueError):
    """The graph is badly built: found when it is compiled."""


class NodeOutputError(ValueError):
    """A node returned something its declaration or the state does not allow."""


@dataclass(frozen=True)
class NodeSpec:
    function: Callable[[AgentState], AgentState]
    writes: frozenset[str]  # the fields of the state it may change


NODES: dict[str, NodeSpec] = {
    "receive_question": NodeSpec(nodes.receive_question, frozenset({"question", "error", "pending", "memories", "client"})),
    "guard_input": NodeSpec(nodes.guard_input, frozenset({"verdict", "answer", "guard"})),
    "chat_reply": NodeSpec(nodes.chat_reply, frozenset({"answer", "guard"})),
    "guard_output": NodeSpec(nodes.guard_output, frozenset({"answer", "guard"})),
    "resolve_proposal": NodeSpec(nodes.resolve_proposal, frozenset({"decision", "answer", "question", "memories"})),
    "choose_sources": NodeSpec(nodes.choose_sources, frozenset({"sources", "requests", "reasons"})),
    "lookup_tickets": NodeSpec(nodes.lookup_tickets, frozenset({"tickets"})),
    "ticket_fallback": NodeSpec(nodes.ticket_fallback, frozenset({"tickets"})),
    "lookup_inventory": NodeSpec(nodes.lookup_inventory, frozenset({"inventory"})),
    "inventory_fallback": NodeSpec(nodes.inventory_fallback, frozenset({"inventory"})),
    "retrieve": NodeSpec(nodes.retrieve, frozenset({"context", "guard"})),
    "generate_answer": NodeSpec(nodes.generate_answer, frozenset({"answer", "proposal", "guard"})),
    "assess_statement": NodeSpec(nodes.assess_statement, frozenset({"answer", "proposal"})),
    "memory_notes": NodeSpec(nodes.memory_notes, frozenset({"answer"})),
    "no_information": NodeSpec(nodes.no_information, frozenset({"answer"})),
    "compose_answer": NodeSpec(nodes.compose_answer, frozenset({"answer"})),
}


def route_after_question(state: AgentState) -> str:
    """With a signed-in customer the message goes through the guardrails first; without one the graph is what it always was."""
    if state.get("error"):
        return "stop"
    if state.get("user"):
        return "guard"
    return "search"


def route_after_guard(state: AgentState) -> str:
    """A refusal is already answered; small talk goes to its own node; a waiting proposal is answered before anything else; the rest is searched."""
    if state.get("answer"):
        return "refused"
    if state.get("verdict") == "chat":
        return "chat"
    return "reply" if state.get("pending") else "search"


def route_after_proposal(state: AgentState) -> str:
    """A yes, a no or an edit alone is already answered; another question in the message, or anything unclear, goes on."""
    return "check" if state.get("answer") else "search"


def finish(state: AgentState) -> str:
    """Where a finished answer goes: the memory notes if there are any, then the check of the answer for a customer, and the end."""
    if has_memory_notes(state):
        return "memory"
    return "check" if state.get("user") else "done"


def after_memory_notes(state: AgentState) -> str:
    return "check" if state.get("user") else "done"


def has_memory_notes(state: AgentState) -> bool:
    """Is there anything about the memory to add to the answer?"""
    return bool(state.get("memories") or state.get("proposal") or state.get("decision"))


def next_source(state: AgentState) -> str:
    """The first source still to be consulted; when none is left, put the answer together."""
    wanted = state.get("sources", [])
    if "statement" in wanted:
        return "statement"
    if "tickets" in wanted and "tickets" not in state:
        return "tickets"
    if "inventory" in wanted and "inventory" not in state:
        return "inventory"
    if "rag" in wanted and "context" not in state:
        return "rag"
    return "compose"


def route_after_tickets(state: AgentState) -> str:
    """To the fallback when there is no data to show; if not, on to the next source."""
    return next_source(state) if state["tickets"]["outcome"] == "found" else "fallback"


def route_after_inventory(state: AgentState) -> str:
    return next_source(state) if state["inventory"]["outcome"] == "found" else "fallback"


def route_after_retrieval(state: AgentState) -> str:
    return "answer" if state.get("context") else "nothing_found"


def route_after_answer(state: AgentState) -> str:
    """With only the knowledge base the answer is already complete."""
    if state.get("sources") != ["rag"]:
        return "compose"
    return finish(state)


def route_to_end(state: AgentState) -> str:
    return finish(state)


def _checked(name: str, spec: NodeSpec) -> Callable[[AgentState], AgentState]:
    def run(state: AgentState) -> AgentState:
        update = spec.function(state)
        if not isinstance(update, dict) or not set(update) <= spec.writes:
            raise NodeOutputError(f"the node {name} may only change {sorted(spec.writes)}")
        wrong = sorted(key for key, value in update.items() if not isinstance(value, FIELD_TYPES[key]))
        if wrong:
            raise NodeOutputError(f"the node {name} wrote the wrong type in {wrong}")
        return update

    return run


def build_graph(specs: dict[str, NodeSpec] = NODES) -> StateGraph:
    """The graph, not compiled yet."""
    builder = StateGraph(AgentState)
    for name, spec in specs.items():
        builder.add_node(name, _checked(name, spec))
    onwards = {"tickets": "lookup_tickets", "inventory": "lookup_inventory", "rag": "retrieve", "compose": "compose_answer"}
    after_tickets = {key: node for key, node in onwards.items() if key != "tickets"}
    after_inventory = {"rag": "retrieve", "compose": "compose_answer"}
    builder.add_edge(START, "receive_question")
    ending = {"done": END, "check": "guard_output", "memory": "memory_notes"}
    builder.add_conditional_edges("receive_question", route_after_question, {"guard": "guard_input", "search": "choose_sources", "stop": END})
    builder.add_conditional_edges("guard_input", route_after_guard, {"search": "choose_sources", "reply": "resolve_proposal", "chat": "chat_reply", "refused": END})
    builder.add_edge("chat_reply", "guard_output")
    builder.add_conditional_edges("resolve_proposal", route_after_proposal, {"search": "choose_sources", "check": "guard_output"})
    builder.add_conditional_edges("choose_sources", next_source, {**{key: onwards[key] for key in ("tickets", "inventory", "rag")}, "statement": "assess_statement"})
    builder.add_conditional_edges("assess_statement", route_to_end, ending)
    builder.add_conditional_edges("lookup_tickets", route_after_tickets, {**after_tickets, "fallback": "ticket_fallback"})
    builder.add_conditional_edges("ticket_fallback", next_source, after_tickets)
    builder.add_conditional_edges("lookup_inventory", route_after_inventory, {**after_inventory, "fallback": "inventory_fallback"})
    builder.add_conditional_edges("inventory_fallback", next_source, after_inventory)
    builder.add_conditional_edges("retrieve", route_after_retrieval, {"answer": "generate_answer", "nothing_found": "no_information"})
    builder.add_conditional_edges("generate_answer", route_after_answer, {**ending, "compose": "compose_answer"})
    builder.add_conditional_edges("no_information", route_after_answer, {**ending, "compose": "compose_answer"})
    builder.add_conditional_edges("compose_answer", route_to_end, ending)
    builder.add_conditional_edges("memory_notes", after_memory_notes, {"check": "guard_output", "done": END})
    builder.add_edge("guard_output", END)
    return builder


def _arrows(builder: StateGraph) -> dict[str, set[str]]:
    """Where each node can go, from the edges as declared."""
    arrows: dict[str, set[str]] = {}
    for source, target in builder.edges:
        arrows.setdefault(source, set()).add(target)
    for source, branches in builder.branches.items():
        for branch in branches.values():
            if not branch.ends:
                raise GraphStructureError(f"the conditional edge of {source} has to name the nodes it can go to")
            arrows.setdefault(source, set()).update(branch.ends.values())
    return arrows


def _reached(start: str, arrows: dict[str, set[str]]) -> set[str]:
    seen, pending = set(), [start]
    while pending:
        for target in arrows.get(pending.pop(), ()):
            if target not in seen:
                seen.add(target)
                pending.append(target)
    return seen


def compile_graph(builder: StateGraph | None = None, specs: dict[str, NodeSpec] = NODES, checkpointer=None):
    """The compiled graph, ready to run. Raises ``GraphStructureError`` saying what is wrong.

    With a ``checkpointer`` the state is saved after every step, so a run can be inspected and resumed (see ``trace.py``).
    """
    for name, spec in specs.items():
        unknown = sorted(spec.writes - set(AgentState.__annotations__))
        if unknown:
            raise GraphStructureError(f"the node {name} writes {unknown}, which the state does not have")
    builder = builder if builder is not None else build_graph(specs)
    try:
        compiled = builder.compile(checkpointer=checkpointer)
    except ValueError as problem:
        raise GraphStructureError(str(problem)) from problem
    arrows = _arrows(builder)
    unreachable = sorted(set(builder.nodes) - _reached(START, arrows))
    if unreachable:
        raise GraphStructureError(f"no edge leads to {unreachable}")
    stuck = sorted(name for name in builder.nodes if END not in _reached(name, arrows))
    if stuck:
        raise GraphStructureError(f"there is no way from {stuck} to the end")
    return compiled


GRAPH = compile_graph()
