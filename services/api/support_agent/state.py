"""The state that travels between the nodes: only what a node needs to decide or to answer. No conversation history: each question is answered on its own."""

from __future__ import annotations

from typing import TypedDict, get_origin, get_type_hints


class AgentState(TypedDict, total=False):
    question: str  # what the salesperson asked, as received_question() leaves it
    context: list[dict]  # what retrieve() found (payloads of the knowledge base); empty when nothing is close enough
    answer: str  # the final answer
    error: str  # why the question cannot be processed (an empty question); no answer then


# the type each field must have, taken from the state itself: a node that writes something else is stopped (LangGraph itself would not notice)
FIELD_TYPES: dict[str, type] = {name: get_origin(hint) or hint for name, hint in get_type_hints(AgentState).items()}
