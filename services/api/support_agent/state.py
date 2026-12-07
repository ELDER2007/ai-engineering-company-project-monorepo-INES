"""The state that travels between the nodes: only what a node needs to decide or to answer. No conversation history: what lasts between questions is the memory (``memory/``)."""

from __future__ import annotations

from typing import TypedDict, get_origin, get_type_hints


class AgentState(TypedDict, total=False):
    question: str  # what the person asked, as receive_question() leaves it
    sources: list[str]  # which sources it needs, in order: "tickets", "inventory", "rag"
    requests: dict  # the input of each tool
    reasons: list[str]  # why those sources, to be read in the trace
    tickets: dict  # what the ticket tool answered (TicketResult)
    inventory: dict  # what the inventory tool answered (InventoryResult)
    context: list[dict]  # what retrieve() found (payloads of the knowledge base); empty when nothing is close enough
    answer: str  # the final answer
    error: str  # why the question cannot be processed (an empty question); no answer then
    user: str  # who asks. Without it there is no memory: nothing is read, proposed or saved
    staff: bool  # the signed-in person is Nexova's own (role admin or manager): only they have memory. Set by the caller, never from the message
    memories: list[dict]  # approved facts related to the question
    pending: dict  # the proposal this person has not answered yet
    decision: dict  # how the reply to that proposal was read: {"status": ...}
    proposal: dict  # what the model suggested to remember, still to be checked and offered
    client: str  # the client company of the signed-in customer, from ``guardrails.accounts`` (never from the message); "" when none is linked
    verdict: str  # what ``guardrails.scope`` made of the message: support, chat or the kind of refusal
    guard: list[str]  # codes of what the guardrails did in this run (a refusal, a sentence removed from a document, an answer held back): never the text itself


# the type each field must have, taken from the state itself: a node that writes something else is stopped (LangGraph itself would not notice)
FIELD_TYPES: dict[str, type] = {name: get_origin(hint) or hint for name, hint in get_type_hints(AgentState).items()}
