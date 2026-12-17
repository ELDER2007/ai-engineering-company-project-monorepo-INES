"""The nodes of the graph. Each one does one thing and returns only the fields of the state it changes."""

from __future__ import annotations

from data.pipelines import rag as pipeline

from . import llm_router, messages
from .memory import assess, decisions, policy, store, texts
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
    update: AgentState = {"question": question.strip()}
    if state.get("user"):  # read the memory: what this person has not answered yet and what is known about the question
        waiting = store.pending(state["user"])
        if waiting:
            update["pending"] = waiting
        known = store.recall(question)
        if known:
            update["memories"] = known
    return update


def resolve_proposal(state: AgentState) -> AgentState:
    """Classify the message against the pending proposal and record the decision. A yes, a no or an edit alone is answered here; if the same message goes
    on with another question, that question follows the graph. Anything unclear discards the proposal and the whole message goes on as a new question."""
    waiting, message, user = state["pending"], state["question"], state["user"]
    reply = decisions.classify(message)
    if waiting["expired"]:
        status, notice = "discarded_expired", texts.EXPIRED
    elif reply.label == "unclear":
        status, notice = "discarded_unclear", texts.UNCLEAR
    elif reply.label == "edited" and (len(reply.fact) > policy.MAX_FACT_LENGTH or policy.forbidden(reply.fact)):
        status, notice = "blocked_by_rules", texts.BLOCKED.format(why=policy.forbidden(reply.fact) or "el texto es demasiado largo")
    else:
        status = reply.label
        notice = texts.REJECTED if status == "rejected" else texts.SAVED.format(fact=reply.fact or waiting["fact"])
    recorded = store.decide(waiting["id"], user, status, message, reply.fact)
    if recorded is None:
        recorded, notice = "already_decided", texts.EXPIRED
    elif recorded == "approved_not_saved_full":
        notice = texts.FULL
    elif recorded == "approved_not_saved_limit":
        notice = texts.LIMIT.format(limit=store.MAX_APPROVALS_PER_DAY)
    for gone in store.removals(waiting["id"]):  # the memory is never cleaned behind the person's back
        if gone["why"] == "expired":
            notice += "\n" + texts.RETIRED.format(days=store.EXPIRE_DAYS, fact=gone["fact"])
    update: AgentState = {"decision": {"status": recorded, "notice": notice}}
    if reply.rest:  # answered and went on: the rest of the message is the question now
        return {**update, "question": reply.rest, "memories": store.recall(reply.rest)}
    if reply.label == "unclear":
        return update
    return {**update, "answer": notice}


def choose_sources(state: AgentState) -> AgentState:
    """Decide which sources the question needs: the rules of ``routing.py`` or, if it is turned on, ``llm_router.py``. It consults no source."""
    if state.get("user") and policy.worth_assessing(state["question"]):
        return {"sources": ["statement"], "requests": {}, "reasons": ["cuenta algo nuevo o corregido: se evalúa si recordarlo"]}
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
    if not state.get("user"):
        return {"answer": pipeline.generate_answer(question, state["context"])}
    return _assessed(state, *assess.with_knowledge(question, state["context"], state.get("memories", [])))


def _assessed(state: AgentState, answer: str, suggested: dict | None) -> AgentState:
    """The answer and the suggestion, already checked: of what may never be kept only the reason goes on, so its text reaches no later step or record."""
    if not suggested:
        return {"answer": answer}
    # the message itself is checked too: a model that rewrites a salary as something else must not get it through
    why = policy.forbidden(suggested["fact"]) or policy.forbidden(state["question"])
    return {"answer": answer, "proposal": {"blocked": why} if why else suggested}


def assess_statement(state: AgentState) -> AgentState:
    """The person states something: one model call writes the reply and says whether there is anything to remember. Nothing is saved here."""
    return _assessed(state, *assess.about_a_statement(state["question"], state.get("memories", [])))


def memory_notes(state: AgentState) -> AgentState:
    """Add to the answer, by code: what was discarded, what is already remembered and, if the rules allow it, the question whether to remember."""
    parts = []
    if state.get("decision"):  # what was done with the previous proposal, before the answer to the new question
        parts.append(state["decision"]["notice"])
    parts.append(state["answer"])
    known = state.get("memories", [])
    if known:
        parts.append(texts.recalled(known))
    suggested = state.get("proposal")
    if suggested and "blocked" in suggested:
        store.record_blocked(state["user"], suggested["blocked"])
        parts.append(texts.BLOCKED.format(why=suggested["blocked"]))
    elif suggested and store.already_known(suggested["fact"]):
        parts.append(texts.KNOWN)
    elif suggested:
        made = store.propose(state["user"], suggested["kind"], suggested["business_line"], suggested["fact"], suggested["reason"], state["question"])
        if made:  # only one pending at a time
            parts.append(texts.question(made))
    return {"answer": "\n\n".join(parts)}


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
