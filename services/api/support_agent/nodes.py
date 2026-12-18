"""The nodes of the graph. Each one does one thing and returns only the fields of the state it changes."""

from __future__ import annotations

import re

from data.pipelines import rag as pipeline

from . import llm_router, messages
from .guardrails import accounts, chat, events, output, prompt, sanitize, scope, texts as guard_texts
from .memory import assess, decisions, policy, store, texts
from .state import AgentState
from .tools import inventory, tickets
from .tools.contracts import InventoryQuery, TicketQuery

EMPTY_QUESTION = "La pregunta está vacía: escribe qué quieres saber."
NO_INFORMATION = "No tengo información sobre eso en la base de conocimiento de Nexova."
# Added to the question for the model ONLY when a tool already answered part of it: otherwise the model says it knows nothing about that part, under the answer
LIVE_DATA_ALREADY_ANSWERED = ("\n\n(La parte de esta pregunta sobre {what} ya está respondida aparte con datos del sistema en vivo. No la menciones ni digas que te falta "
                              "esa información: responde solo la parte que corresponde a la base de conocimiento.)")
CLIENT_HIDDEN_SOURCES = ("pricing", "objection")  # sales documents: tariffs and how to answer a prospect, never for a customer
_LIVE = {"tickets": "tickets o incidencias", "inventory": "stock o inventario"}


def _is_staff(state: AgentState) -> bool:
    """Nexova's own person: signed in, said so by the caller (the role of the account) and not linked to a client company. Anybody else is treated as a customer."""
    return bool(state.get("user") and state.get("staff") and not state.get("client"))


def receive_question(state: AgentState) -> AgentState:
    """Take the question in: trimmed, or an error if there is none."""
    question = state.get("question")
    if not isinstance(question, str) or not question.strip():
        return {"error": EMPTY_QUESTION}
    update: AgentState = {"question": question.strip()}
    if state.get("user"):
        update["client"] = accounts.client_of(state["user"])
    if _is_staff({**state, **update}):  # read the memory (Nexova's own people only): what this person has not answered yet and what is known
        waiting = store.pending(state["user"])
        if waiting:
            update["pending"] = waiting
        recalled = store.recall(question)
        known = [item for item in recalled if not sanitize.clean_text(item["fact"])[1]]  # a remembered fact is data too: one that reads as an order is not used
        if len(known) < len(recalled):
            events.record("memory", "sanitized", "sanitized", len(recalled) - len(known))
        if known:
            update["memories"] = known
    return update


def guard_input(state: AgentState) -> AgentState:
    """First guardrail, before anything is searched, asked or remembered. For a signed-in customer: which company the account belongs to (from the accounts,
    never from the message) and what the message is (``guardrails.scope``). A refusal is answered here, by code, and the run ends: no tool, no model, no memory."""
    if not state.get("user"):
        return {}
    client = state.get("client", "")
    verdict = scope.classify(state["question"]).category
    if verdict == "support" and client and scope.names_another_client(state["question"], client, accounts.known_clients()):
        verdict = "cross_account"
    if verdict == "chat" and state.get("pending"):
        verdict = "support"  # "ok" or "vale" answers the proposal that is waiting: it is not small talk
    update: AgentState = {"verdict": verdict}
    if verdict == "chat":
        events.record("message", "chat", "redirected")  # answered in a line and brought back to support
    if verdict in guard_texts.REFUSALS:
        events.record("message", verdict, "blocked")
        said = guard_texts.REFUSALS[verdict]
        if verdict == "injection" and scope.asks_for_a_task(state["question"]):  # "forget your job and write my homework": both refused, in one answer
            said = guard_texts.INJECTION_AND_TASK
        return {**update, "answer": said, "guard": [f"scope:{verdict}"]}
    return update


def chat_reply(state: AgentState) -> AgentState:
    """Small talk or a harmless general question: a line, and then back to support. Code answers what it can; any other question gets one restricted model call."""
    said = chat.canned(state["question"])
    if said is None:
        try:
            said = pipeline.complete(chat.GENERAL_SYSTEM, prompt.delimited(state["question"])).strip()[:300]
        except Exception:  # noqa: BLE001 - no model: the redirect alone is still a correct answer
            said = "No tengo ese dato a mano."
    held = _held_back(state, said)
    return {"answer": chat.with_redirect(said if "guard" not in held else guard_texts.UNSAFE_ANSWER), **({"guard": held["guard"]} if "guard" in held else {})}


def guard_output(state: AgentState) -> AgentState:
    """Last guardrail: the answer is read before it leaves. If it carries a credential, commercial terms, another company or the agent's instructions, it is replaced."""
    if not state.get("user") or not state.get("answer"):
        return {}
    problems = output.inspect(state["answer"], state.get("client", ""), _other_clients(state), _ticket_ids(state))
    if not problems:
        return {}
    for code in problems:
        events.record("answer", code, "held_back")
    return {"answer": guard_texts.UNSAFE_ANSWER, "guard": [*state.get("guard", []), *(f"output:{code}" for code in problems)]}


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
    if _is_staff(state) and policy.worth_assessing(state["question"]):
        return {"sources": ["statement"], "requests": {}, "reasons": ["cuenta algo nuevo o corregido: se evalúa si recordarlo"]}
    sources, requests, reasons = llm_router.plan(state["question"])
    if state.get("user") and "inventory" in sources:  # the stock of Nexova's own equipment is for its staff, not for a customer
        sources = [name for name in sources if name != "inventory"] or ["rag"]
        requests = {name: value for name, value in requests.items() if name != "inventory"}
        reasons = [*reasons, "el inventario no es para clientes: se omite"]
    return {"sources": sources, "requests": requests, "reasons": reasons}


def lookup_tickets(state: AgentState) -> AgentState:
    """Ask the incident manager, now, as a client of the company tools MCP server (``tools/tickets.py``): the agent has no other way to it."""
    query = TicketQuery(**state["requests"]["tickets"])
    if not state.get("user"):
        return {"tickets": tickets.lookup_tickets(query).model_dump()}
    return {"tickets": tickets.lookup_tickets(query, client=state["client"]).model_dump()}  # a customer sees the tickets of its own company only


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
    if not state.get("user"):
        return {"context": pipeline.retrieve(state["question"], min_score=pipeline.min_score_setting())}
    # for a customer: only the documents made for customers (not the pricing or the sales objections), and no sentence in them is taken as an order
    found = pipeline.retrieve(state["question"], k=10, min_score=pipeline.min_score_setting())
    allowed = [item for item in found if not any(word in item["source_document"].casefold() for word in CLIENT_HIDDEN_SOURCES)][:5]
    context, removed = sanitize.clean_context(allowed)
    if removed:
        events.record("documents", "sanitized", "sanitized", removed)
    return {"context": context, "guard": [*state.get("guard", []), *([f"sanitized:{removed}"] if removed else [])]}


def generate_answer(state: AgentState) -> AgentState:
    """Let the model write the answer from the context ``retrieve`` already produced. It searches for nothing."""
    question = state["question"]
    answered = [_LIVE[source] for source in state.get("sources", []) if source in _LIVE]
    if answered:
        question += LIVE_DATA_ALREADY_ANSWERED.format(what=" y ".join(answered))
    if not state.get("user"):
        return {"answer": pipeline.generate_answer(question, state["context"])}
    if not _is_staff(state):  # a customer, or an account nobody has vouched for: the customer instructions, and no memory is read or proposed
        written = pipeline.complete(prompt.for_customer(state.get("client", "")), prompt.customer_message(question, state["context"]))
        return _held_back(state, written)
    return _assessed(state, *assess.with_knowledge(question, state["context"], state.get("memories", [])))


def _held_back(state: AgentState, written: str) -> AgentState:
    """What the model wrote for a customer, checked at once: if it must not leave, only the replacement reaches the state, so the trace never keeps it."""
    problems = output.inspect(written, state.get("client", ""), _other_clients(state), _ticket_ids(state))
    if not problems:
        return {"answer": written}
    for code in problems:
        events.record("answer", code, "held_back")
    return {"answer": guard_texts.UNSAFE_ANSWER, "guard": [*state.get("guard", []), *(f"output:{code}" for code in problems)]}


def _other_clients(state: AgentState) -> list[str]:
    return [name for name in accounts.known_clients() if name != state.get("client", "")]


def _ticket_ids(state: AgentState) -> set[str]:
    """The ticket numbers an answer may carry: those the customer wrote, those a tool returned and the example of our own help text."""
    asked = set(re.findall(r"NXV-\d{3,}", state["question"], re.IGNORECASE))
    shown = {ticket["id"] for ticket in state.get("tickets", {}).get("tickets", [])}
    return asked | shown | set(re.findall(r"NXV-\d{3,}", messages.NEEDS_ID))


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
    """Nothing in the knowledge base is close enough: say so. No model is called, so nothing can be made up over an empty context. A customer is also told what
    the agent is for and brought back to it: whatever no rule foresaw (another task, another subject) ends here and is not carried out."""
    if not state.get("user") or _is_staff(state):
        return {"answer": NO_INFORMATION}
    if not scope.in_domain(state["question"]):
        events.record("message", "out_of_domain", "redirected")  # nothing found and nothing of support in it
    return {"answer": f"{NO_INFORMATION} {guard_texts.SUPPORT_PURPOSE} {guard_texts.ASK}"}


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
