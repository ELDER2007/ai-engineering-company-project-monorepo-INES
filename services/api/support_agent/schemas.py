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
