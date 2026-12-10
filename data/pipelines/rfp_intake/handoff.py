"""The handoff to part 2: what the synthesizer leaves on a ticket in `analisis_completo`.

Part 2 (drafting and evaluating each section) starts from this alone: it does not read the PDF again. The ticket also keeps
the Markdown of the document. Read it with ``interface.get_handoff``; ``interface.ready_for_drafting`` lists who waits.
A change that breaks readers of this shape must raise ``VERSION``.
"""

from pydantic import BaseModel, Field

from data.pipelines.rfp_intake.agents import Assignment, KeyAspects, Metadata
from data.pipelines.rfp_intake.departments import DEPARTMENTS

VERSION = 1
# The status a ticket takes when part 2 picks it up (briefing, section 2.3).
NEXT_STATUS = "generando_borrador"


class Workstream(BaseModel):
    department_id: str
    department_name: str
    owner: str
    extracts: list[str]
    key_aspects: KeyAspects


class SalesRequest(BaseModel):
    """What Sales has to ask one lead for, and what is still to be asked to the client about that part."""

    department_id: str
    department_name: str
    owner: str
    # What the lead contributes to the proposal (briefing), and what the analysis says has to be done for this client.
    ask_for: list[str]
    tasks: list[str]
    ask_the_client: list[str]


class Handoff(BaseModel):
    version: int = VERSION
    next_status: str = NEXT_STATUS
    ticket_id: str
    rfp_id: str
    currency: str | None
    metadata: Metadata
    overview: str
    # Sentences of the document that ask for something no department offers.
    not_covered: list[str] = Field(default_factory=list)
    sales_requests: list[SalesRequest]
    workstreams: list[Workstream]


def workstreams(plan: list[Assignment], sections: dict[str, KeyAspects]) -> list[Workstream]:
    return [
        Workstream(
            department_id=assignment.department_id,
            department_name=DEPARTMENTS[assignment.department_id].name,
            owner=DEPARTMENTS[assignment.department_id].lead,
            extracts=assignment.extracts,
            key_aspects=sections[assignment.department_id],
        )
        for assignment in plan
    ]


def sales_requests(streams: list[Workstream]) -> list[SalesRequest]:
    """Built from the checked analysis, not written again by a model."""
    return [
        SalesRequest(
            department_id=stream.department_id,
            department_name=stream.department_name,
            owner=stream.owner,
            ask_for=list(DEPARTMENTS[stream.department_id].contributes),
            tasks=stream.key_aspects.tasks or [stream.key_aspects.summary],
            ask_the_client=stream.key_aspects.open_questions,
        )
        for stream in streams
    ]
