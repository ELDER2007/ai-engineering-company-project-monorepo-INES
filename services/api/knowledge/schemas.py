"""What ``POST /knowledge/query`` receives and answers."""

from __future__ import annotations

from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints

MAX_QUESTION_LENGTH = 2000  # a question asked before or during a call is short; it also bounds what is sent to the model


class KnowledgeQuestion(BaseModel):
    """Body of ``POST /knowledge/query``."""

    model_config = ConfigDict(extra="forbid")

    question: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_QUESTION_LENGTH)]


class KnowledgeAnswer(BaseModel):
    """The text the model wrote. Nothing else: no fragment, no score, nothing of the search."""

    answer: str
