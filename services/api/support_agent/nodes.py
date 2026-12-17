"""The nodes of the graph. Each one does one thing and returns only the fields of the state it changes."""

from __future__ import annotations

from data.pipelines import rag as pipeline

from . import llm_router, messages
from .state import AgentState
from .tools import inventory, tickets
from .tools.contracts import InventoryQuery, TicketQuery

EMPTY_QUESTION = "La pregunta está vacía: escribe qué quieres saber."
NO_INFORMATION = "No tengo información sobre eso en la base de conocimiento de Nexova."
# Added to the question for the model ONLY when a tool already answered part of it: otherwise the model says it knows nothing about that part, under the answer
LIVE_DATA_ALREADY_ANSWERED = ("\n\n(La parte de esta pregunta sobre {what} ya está respondida aparte con datos del sistema en vivo. No la menciones ni digas que te falta "
                              "esa información: responde solo la parte que corresponde a la base de conocimiento.)")
_LIVE = {"tickets": "tickets o incidencias", "inventory": "stock o inventario"}


def receive_question(state: AgentState) -> AgentState:
    """Take the question in: trimmed, or an error if there is none."""
    question = state.get("question")
    if not isinstance(question, str) or not question.strip():
        return {"error": EMPTY_QUESTION}
    return {"question": question.strip()}


def choose_sources(state: AgentState) -> AgentState:
    """Decide which sources the question needs: the rules of ``routing.py`` or, if it is turned on, ``llm_router.py``. It consults no source."""
    sources, requests, reasons = llm_router.plan(state["question"])
    return {"sources": sources, "requests": requests, "reasons": reasons}


def lookup_tickets(state: AgentState) -> AgentState:
    """Ask the incident manager, now, as a client of the company tools MCP server (``tools/tickets.py``): the agent has no other way to it."""
    return {"tickets": tickets.lookup_tickets(TicketQuery(**state["requests"]["tickets"])).model_dump()}


def lookup_inventory(state: AgentState) -> AgentState:
    """Ask the inventory manager, now."""
    return {"inventory": inventory.lookup_stock(InventoryQuery(**state["requests"]["inventory"])).model_dump()}


def ticket_fallback(state: AgentState) -> AgentState:
    """The ticket could not be confirmed: say so honestly. No state is invented."""
    return {"tickets": {**state["tickets"], "message": messages.ticket_fallback(state["tickets"], state["requests"]["tickets"])}}


def inventory_fallback(state: AgentState) -> AgentState:
    return {"inventory": {**state["inventory"], "message": messages.inventory_fallback(state["inventory"])}}


def retrieve(state: AgentState) -> AgentState:
    """Search the knowledge base with the ``retrieve()`` of the RAG, with the same minimum similarity ``query()`` uses."""
    return {"context": pipeline.retrieve(state["question"], min_score=pipeline.min_score_setting())}


def generate_answer(state: AgentState) -> AgentState:
    """Let the model write the answer from the context ``retrieve`` already produced. It searches for nothing."""
    question = state["question"]
    answered = [_LIVE[source] for source in state.get("sources", []) if source in _LIVE]
    if answered:
        question += LIVE_DATA_ALREADY_ANSWERED.format(what=" y ".join(answered))
    return {"answer": pipeline.generate_answer(question, state["context"])}


def no_information(state: AgentState) -> AgentState:
    """Nothing in the knowledge base is close enough: say so. No model is called, so nothing can be made up over an empty context."""
    return {"answer": NO_INFORMATION}


def compose_answer(state: AgentState) -> AgentState:
    """Put together, in the order they were consulted, what the tools said and (if it was asked) what the knowledge base said."""
    change = state.get("requests", {}).get("change_requested", False)
    parts = [messages.READ_ONLY] if change else []
    for source in state["sources"]:
        if change and source == "tickets" and state["tickets"]["outcome"] == "needs_id":
            continue  # "create a ticket": there is nothing to look up, and asking for its number would make no sense
        if source == "tickets":
            parts.append(state["tickets"].get("message") or messages.tickets_found(state["tickets"], state["requests"]["tickets"]))
        elif source == "inventory":
            parts.append(state["inventory"].get("message") or messages.inventory_found(state["inventory"]))
        else:
            parts.append(state["answer"])
    return {"answer": "\n\n".join(parts)}
