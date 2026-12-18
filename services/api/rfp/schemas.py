"""Responses of the RFP routes."""

from datetime import datetime

from pydantic import BaseModel

from data.pipelines.rfp_intake.handoff import Handoff


class TicketAccepted(BaseModel):
    ticket_id: str
    rfp_id: str
    status: str


class TicketSummary(BaseModel):
    ticket_id: str
    rfp_id: str
    status: str
    original_filename: str
    raw_pdf_path: str
    created_at: datetime
    updated_at: datetime
    discard_reason: str | None
    error: str | None
    client_name: str | None
    departments_needed: list[str]


class Figure(BaseModel):
    what: str
    value: str
    quote: str


class KeyAspects(BaseModel):
    summary: str
    tasks: list[str]
    figures: list[Figure]
    open_questions: list[str]


class Section(BaseModel):
    department_id: str
    department_name: str
    ask: str
    key_aspects: KeyAspects


class Readability(BaseModel):
    word_count: int
    estimated_tokens: int
    flesch: float | None
    flesch_kincaid: float | None
    gunning_fog: float | None
    note: str


class Metadata(BaseModel):
    client_name: str | None
    client_hq: str | None
    client_contact: str | None
    currency: str | None
    services_requested: list[str]
    scope: str | None
    deadline: str | None
    budget_range: str | None
    departments_needed: list[str]
    readability: Readability
    overview: str | None


class TicketDetail(TicketSummary):
    metadata: Metadata | None
    sections: list[Section]
    handoff: Handoff | None
