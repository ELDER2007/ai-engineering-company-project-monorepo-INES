"""The handoff to part 3: what the drafting leaves for a ticket whose sections wait for their department's approval.

For every active department it carries the generated content and the structured evaluation result. A section that used up its
iterations is still here, marked ``needs_human_review``, with its last draft and last evaluation: it is never dropped, and
neither is the ticket. A change that breaks readers of this shape must raise ``VERSION``.
"""

from typing import Literal

from pydantic import BaseModel, Field

from data.pipelines.rfp_intake.evaluation import EvaluationResult

VERSION = 1
SectionStatus = Literal["passed", "needs_human_review"]


class SectionOutcome(BaseModel):
    department_id: str
    department_name: str
    owner: str
    # "passed": the three evaluators accepted the last draft. "needs_human_review": they did not, and the loop stopped.
    status: SectionStatus
    draft_content: str
    # The evaluation of the draft above (the last one).
    evaluation: EvaluationResult
    iterations: int
    # Why a section was sent to a person without using all its iterations (something a rewrite cannot fix), if so.
    stopped_early: bool = False
    # Every evaluation of the loop, in order: what was wrong at each attempt.
    history: list[EvaluationResult] = Field(default_factory=list)


class DraftHandoff(BaseModel):
    version: int = VERSION
    ticket_id: str
    rfp_id: str
    currency: str | None
    client_name: str | None
    sections: list[SectionOutcome]
    needs_human_review: list[str] = Field(default_factory=list)
    max_iterations: int
