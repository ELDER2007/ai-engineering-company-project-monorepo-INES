"""What ``POST /agent/query`` receives and answers."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

MAX_QUESTION_LENGTH = 2000  # the same as /knowledge/query: it bounds what is sent to the models


class AgentQuestion(BaseModel):
    """Body of ``POST /agent/query``. An empty question is not refused here: the graph does that, and says why."""

    model_config = ConfigDict(extra="forbid")

    question: Annotated[str, StringConstraints(max_length=MAX_QUESTION_LENGTH)]


class AgentAnswer(BaseModel):
    """The answer and the id of the run, to find its trace. No fragment, score or step reaches the client."""

    answer: str
    run_id: str


class GuardrailCount(BaseModel):
    """How many times one guardrail did one thing: never the text of a message, an answer or a document."""

    guardrail: str
    code: str
    kind: str
    action: str
    count: int


class GuardrailSummary(BaseModel):
    """``GET /agent/guardrails/summary``: totals by kind of failure (security, content, structural) and by guardrail."""

    total: int
    by_kind: dict[str, int]
    guardrails: list[GuardrailCount]
