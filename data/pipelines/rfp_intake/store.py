"""PostgreSQL tables of the RFP intake (SQLModel), on the same database stack as the inventory (``DATABASE_URL``).

They have their own registry, so they are created by :func:`init_tables` and never mixed with the inventory's metadata.
The engine is always given by the caller. ``draft_content`` and ``evaluation_results`` are filled by part 2; the approval
columns belong to part 3 and stay empty.
"""

from datetime import datetime, timezone
from enum import StrEnum

from sqlalchemy import JSON, Column, Text, UniqueConstraint, text
from sqlalchemy.orm import registry
from sqlmodel import DateTime, Field, SQLModel


class TicketStatus(StrEnum):
    analizando = "analizando"
    descartado = "descartado"
    analisis_completo = "analisis_completo"
    # Part 2 (drafting and evaluating each section): briefing, section 2.3.
    generando_borrador = "generando_borrador"
    en_evaluacion = "en_evaluación"
    needs_human_review = "needs_human_review"


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _timestamp():
    return Field(default_factory=utcnow, sa_type=DateTime(timezone=True))


class RFPBase(SQLModel, registry=registry()):
    pass


class Ticket(RFPBase, table=True):
    __tablename__ = "rfp_tickets"

    ticket_id: str = Field(primary_key=True)
    rfp_id: str = Field(unique=True, index=True)
    status: str = Field(index=True)
    raw_pdf_path: str
    original_filename: str
    created_by: str
    created_at: datetime = _timestamp()
    updated_at: datetime = _timestamp()
    discard_reason: str | None = None
    # Why the analysis could not finish (the status stays `analizando`: none of the three statuses means "failed").
    error: str | None = None
    markdown: str | None = Field(default=None, sa_column=Column(Text))
    # A person said that a discarded document is an RFP; kept so that a later retry does not discard it again.
    confirmed_rfp: bool = False
    # What part 2 starts from (see handoff.py); empty until the ticket reaches `analisis_completo`.
    handoff: dict | None = Field(default=None, sa_column=Column(JSON(none_as_null=True)))


class RFPMetadata(RFPBase, table=True):
    __tablename__ = "rfp_metadata"

    rfp_id: str = Field(primary_key=True)
    ticket_id: str = Field(foreign_key="rfp_tickets.ticket_id", unique=True)
    client_name: str | None = None
    client_hq: str | None = None
    client_contact: str | None = None
    services_requested: list = Field(default_factory=list, sa_column=Column(JSON))
    scope: str | None = Field(default=None, sa_column=Column(Text))
    deadline: str | None = None
    budget_range: str | None = None
    departments_needed: list = Field(default_factory=list, sa_column=Column(JSON))
    readability: dict = Field(default_factory=dict, sa_column=Column(JSON))
    overview: str | None = Field(default=None, sa_column=Column(Text))


class DepartmentSection(RFPBase, table=True):
    __tablename__ = "rfp_department_sections"
    __table_args__ = (UniqueConstraint("ticket_id", "department_id", name="uq_rfp_section_ticket_department"),)

    id: int | None = Field(default=None, primary_key=True)
    ticket_id: str = Field(foreign_key="rfp_tickets.ticket_id", index=True)
    department_id: str
    key_aspects: dict = Field(default_factory=dict, sa_column=Column(JSON))
    draft_content: str | None = Field(default=None, sa_column=Column(Text))
    evaluation_results: dict | None = Field(default=None, sa_column=Column(JSON))
    approval_status: str | None = None
    approver: str | None = None
    approved_at: datetime | None = Field(default=None, sa_type=DateTime(timezone=True))


class DraftResult(RFPBase, table=True):
    """The outcome of part 2 for a ticket, written once when every section has been drafted and evaluated.

    It is a table of its own, not columns of the ticket, so the tables that part 1 already created in a database stay as they
    are. A ticket in `generando_borrador` or `en_evaluación` without a row here is still being worked on; with one, it is
    waiting for part 3. ``handoff`` is the contract of ``draft_handoff.py``.
    """

    __tablename__ = "rfp_draft_results"

    ticket_id: str = Field(foreign_key="rfp_tickets.ticket_id", primary_key=True)
    finished_at: datetime = _timestamp()
    handoff: dict = Field(default_factory=dict, sa_column=Column(JSON))


def init_tables(engine) -> None:
    """Create the missing tables. On PostgreSQL also turn row level security on: Supabase exposes tables through its public
    REST API, and with no policy nobody gets in that way. The API connects as the owner of the tables, which is not limited."""
    RFPBase.metadata.create_all(engine)
    if engine.dialect.name == "postgresql":
        with engine.begin() as connection:
            for table in RFPBase.metadata.sorted_tables:
                connection.execute(text(f"ALTER TABLE {table.name} ENABLE ROW LEVEL SECURITY"))
