"""What the rest of the monorepo calls: receive a PDF, run its analysis, read the tickets.

The API and the scripts use only these functions. The database engine is given by the caller.
Uploaded PDFs are runtime artefacts under ``data/raw/rfp_intake/`` (ignored by git); ``RFP_RAW_DIR`` changes the folder.
"""

import logging
import os
import uuid
from datetime import datetime, timezone
from pathlib import Path

from sqlmodel import Session, select, update

from data.pipelines.rfp_intake import llm
from data.pipelines.rfp_intake.agents import MAX_DOCUMENT_CHARS, Model
from data.pipelines.rfp_intake.convert import ConversionError
from data.pipelines.rfp_intake.departments import CURRENCY_BY_HQ, DEPARTMENTS
from data.pipelines.rfp_intake.handoff import Handoff
from data.pipelines.rfp_intake.store import DepartmentSection, DraftResult, RFPMetadata, Ticket, TicketStatus, init_tables, utcnow

__all__ = ["MAX_PDF_BYTES", "InvalidUpload", "NotRetriable", "claim_for_retry", "mark_interrupted", "init_tables", "create_ticket", "process_ticket", "get_ticket", "list_tickets", "get_handoff", "ready_for_drafting"]

logger = logging.getLogger(__name__)

MAX_PDF_BYTES = 10 * 1024 * 1024
_REPO_ROOT = Path(__file__).resolve().parents[3]


class InvalidUpload(ValueError):
    """The uploaded file is not accepted. ``too_large`` tells that case apart."""

    def __init__(self, message: str, too_large: bool = False):
        super().__init__(message)
        self.too_large = too_large


class NotRetriable(ValueError):
    """The ticket is being analysed or already finished: there is nothing to retry."""


def raw_dir() -> Path:
    configured = os.environ.get("RFP_RAW_DIR", "").strip()
    return Path(configured) if configured else _REPO_ROOT / "data" / "raw" / "rfp_intake"


def create_ticket(engine, filename: str, content: bytes, created_by: str) -> dict:
    """Save the PDF and open its ticket in `analizando`. Fast: nothing is analysed here."""
    if len(content) > MAX_PDF_BYTES:
        raise InvalidUpload(f"The PDF is larger than {MAX_PDF_BYTES // (1024 * 1024)} MB.", too_large=True)
    if not content.startswith(b"%PDF-"):
        raise InvalidUpload("The file is not a PDF.")

    ticket_id = str(uuid.uuid4())
    folder = raw_dir()
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / f"{ticket_id}.pdf"  # never the uploaded name: it is untrusted
    path.write_bytes(content)

    ticket = Ticket(
        ticket_id=ticket_id,
        rfp_id=f"RFP-{ticket_id[:8].upper()}",
        status=TicketStatus.analizando,
        raw_pdf_path=str(path.relative_to(_REPO_ROOT)) if path.is_relative_to(_REPO_ROOT) else str(path),
        original_filename=(filename or "document.pdf").replace("\\", "/").rsplit("/", 1)[-1][:200],
        created_by=created_by,
    )
    try:
        with Session(engine) as session:
            session.add(ticket)
            session.commit()
            return _summary(ticket, None)
    except Exception:
        path.unlink(missing_ok=True)  # no ticket, no file
        raise


def claim_for_retry(engine, ticket_id: str) -> dict | None:
    """Put a failed or discarded ticket back in `analizando`; the caller then runs `process_ticket`.

    Retrying a discarded ticket is a person saying "this is an RFP", so the classifier is not asked again. The change is one
    conditional UPDATE: of two people clicking at once, only one starts an analysis. Returns None if there is no ticket.
    """
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        if ticket is None:
            return None
        values = {"status": TicketStatus.analizando, "error": None, "discard_reason": None, "updated_at": utcnow()}
        if ticket.status == TicketStatus.descartado:
            condition = Ticket.status == TicketStatus.descartado
            values["confirmed_rfp"] = True
        else:
            condition = (Ticket.status == TicketStatus.analizando) & Ticket.error.is_not(None)
        claimed = session.exec(update(Ticket).where(Ticket.ticket_id == ticket_id, condition).values(**values))
        if claimed.rowcount != 1:
            raise NotRetriable("Only a failed or discarded ticket can be analysed again.")
        session.commit()
        return _summary(session.get(Ticket, ticket_id), None)


def mark_interrupted(engine) -> int:
    """For the start of the server: an analysis or a drafting that was running died with the previous process, so say so on
    the ticket instead of showing "working" for ever. If it was running elsewhere after all, saving its result clears the mark."""
    with Session(engine) as session:
        marked = session.exec(
            update(Ticket)
            .where(Ticket.status == TicketStatus.analizando, Ticket.error.is_(None))
            .values(error="el análisis se interrumpió porque el servidor se reinició", updated_at=utcnow())
        ).rowcount
        # `generando_borrador` is always unfinished (it may still hold the result of an earlier try); a ticket in `en_evaluación`
        # is unfinished until its result row exists, and finished after that (that is where one that passed everything stays).
        marked += session.exec(
            update(Ticket)
            .where(
                (Ticket.status == TicketStatus.generando_borrador)
                | ((Ticket.status == TicketStatus.en_evaluacion) & Ticket.ticket_id.not_in(select(DraftResult.ticket_id))),
                Ticket.error.is_(None),
            )
            .values(error="la redacción del borrador se interrumpió porque el servidor se reinició", updated_at=utcnow())
        ).rowcount
        session.commit()
        if marked:
            logger.warning("RFP intake: %s analysis(es) or drafting(s) were interrupted by a restart", marked)
        return marked


def process_ticket(engine, ticket_id: str, model: Model | None = None) -> str | None:
    """Run the graph for a ticket and store the outcome. Returns the final status, or None if there is no such ticket.

    It never raises for a failed analysis (it runs in the background): the reason is stored on the ticket.
    Running it again replaces the earlier results.
    """
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        if ticket is None:
            return None
        pdf_path = Path(ticket.raw_pdf_path)
        pdf_path = pdf_path if pdf_path.is_absolute() else _REPO_ROOT / pdf_path
        ticket.status, ticket.error, ticket.discard_reason, ticket.updated_at = TicketStatus.analizando, None, None, utcnow()
        ticket.handoff = None
        confirmed_rfp = ticket.confirmed_rfp
        session.add(ticket)
        _delete_results(session, ticket_id)
        session.commit()

    try:
        # Imported here: LangGraph and the readability library are only needed to analyse, not to serve the API. Inside the
        # try: if they cannot be loaded the ticket has to say that it failed, or it would show "analizando" for ever.
        from data.pipelines.rfp_intake.graph import build_graph

        state = build_graph(model or llm.complete).invoke({"pdf_path": str(pdf_path), "confirmed_rfp": confirmed_rfp})
    except ConversionError:
        return _fail(engine, ticket_id, "no se pudo leer el PDF: puede estar dañado, protegido o contener solo imágenes")
    except llm.ModelError as problem:
        return _fail(engine, ticket_id, f"falló el modelo de IA: {problem}")
    except Exception:
        logger.exception("RFP intake failed for ticket %s", ticket_id)
        return _fail(engine, ticket_id, "error inesperado al analizar el documento")

    try:
        return _save(engine, ticket_id, state)
    except Exception:
        logger.exception("RFP intake could not store the result of ticket %s", ticket_id)
        return _fail(engine, ticket_id, "no se pudo guardar el resultado")


def _fail(engine, ticket_id: str, reason: str) -> str:
    logger.warning("RFP ticket %s: the analysis did not finish: %s", ticket_id, reason)
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        ticket.error, ticket.updated_at = reason[:500], utcnow()
        session.add(ticket)
        session.commit()
        return ticket.status


def _delete_results(session: Session, ticket_id: str) -> None:
    for table in (RFPMetadata, DepartmentSection):
        for row in session.exec(select(table).where(table.ticket_id == ticket_id)).all():
            session.delete(row)
    session.flush()


def _save(engine, ticket_id: str, state: dict) -> str:
    """Ticket, metadata and sections change together or not at all."""
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        ticket.markdown, ticket.error, ticket.updated_at = state["markdown"], None, utcnow()
        classification = state["classification"]
        _delete_results(session, ticket_id)
        if not classification.is_rfp:
            ticket.status, ticket.discard_reason = TicketStatus.descartado, classification.reason
            session.add(RFPMetadata(rfp_id=ticket.rfp_id, ticket_id=ticket_id, readability=state["readability"]))
        else:
            metadata = state["metadata"]
            overview = state["overview"]
            if len(state["markdown"]) > MAX_DOCUMENT_CHARS:
                overview += " Aviso: el documento es muy largo y solo se analizó la primera parte."
            session.add(
                RFPMetadata(
                    rfp_id=ticket.rfp_id,
                    ticket_id=ticket_id,
                    departments_needed=list(state["sections"]),
                    readability=state["readability"],
                    overview=overview,
                    **metadata.model_dump(),
                )
            )
            for department_id, aspects in state["sections"].items():
                session.add(DepartmentSection(ticket_id=ticket_id, department_id=department_id, key_aspects=aspects.model_dump()))
            ticket.status = TicketStatus.analisis_completo
            ticket.handoff = Handoff(
                ticket_id=ticket_id,
                rfp_id=ticket.rfp_id,
                currency=CURRENCY_BY_HQ.get(metadata.client_hq),
                metadata=metadata,
                overview=overview,
                not_covered=state["not_covered"],
                sales_requests=state["sales_requests"],
                workstreams=state["workstreams"],
            ).model_dump(mode="json")
        session.add(ticket)
        session.commit()
        # Only the id and the outcome: never text of the document, which holds client data.
        logger.info("RFP ticket %s: %s", ticket_id, ticket.status)
        return ticket.status


def _utc(value: datetime) -> datetime:
    """SQLite gives back the stored UTC time without its zone; PostgreSQL keeps it."""
    return value if value.tzinfo else value.replace(tzinfo=timezone.utc)


def _summary(ticket: Ticket, metadata: RFPMetadata | None, drafted: bool = False) -> dict:
    return {
        "ticket_id": ticket.ticket_id,
        "rfp_id": ticket.rfp_id,
        "status": str(ticket.status),
        "original_filename": ticket.original_filename,
        "raw_pdf_path": ticket.raw_pdf_path,
        "created_at": _utc(ticket.created_at),
        "updated_at": _utc(ticket.updated_at),
        "discard_reason": ticket.discard_reason,
        "error": ticket.error,
        # Part 2 has finished for this ticket: a draft and its evaluations exist (and it waits for part 3).
        "drafted": drafted,
        "client_name": metadata.client_name if metadata else None,
        "departments_needed": list(metadata.departments_needed or []) if metadata else [],
    }


def list_tickets(engine, limit: int = 50) -> list[dict]:
    """The newest tickets first."""
    with Session(engine) as session:
        query = (
            select(Ticket, RFPMetadata, DraftResult.ticket_id)
            .join(RFPMetadata, RFPMetadata.ticket_id == Ticket.ticket_id, isouter=True)
            .join(DraftResult, DraftResult.ticket_id == Ticket.ticket_id, isouter=True)
            .order_by(Ticket.created_at.desc())
            .limit(limit)
        )
        return [_summary(ticket, metadata, drafted is not None) for ticket, metadata, drafted in session.exec(query).all()]


def get_ticket(engine, ticket_id: str) -> dict | None:
    """One ticket with its metadata and, per department, what to do and whom to ask."""
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        if ticket is None:
            return None
        metadata = session.get(RFPMetadata, ticket.rfp_id)
        rows = session.exec(select(DepartmentSection).where(DepartmentSection.ticket_id == ticket_id)).all()
        result = session.get(DraftResult, ticket_id)
        detail = _summary(ticket, metadata, result is not None)
        detail["handoff"] = ticket.handoff
        detail["metadata"] = None
        if metadata:
            detail["metadata"] = metadata.model_dump(exclude={"rfp_id", "ticket_id"})
            detail["metadata"]["currency"] = CURRENCY_BY_HQ.get(metadata.client_hq)
        order = list(DEPARTMENTS)
        detail["sections"] = [
            {
                "department_id": row.department_id,
                "department_name": DEPARTMENTS[row.department_id].name,
                "ask": DEPARTMENTS[row.department_id].lead,
                "key_aspects": row.key_aspects,
                # Part 2: the draft of the section and how the evaluators judged it (empty until it is drafted).
                "draft_content": row.draft_content,
                "evaluation": row.evaluation_results,
            }
            for row in sorted(rows, key=lambda row: order.index(row.department_id))
        ]
        detail["draft_handoff"] = result.handoff if result else None
        return detail


def get_handoff(engine, ticket_id: str) -> Handoff | None:
    """What part 2 needs to draft the proposal, without reading the PDF again. None until the analysis is complete."""
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        if ticket is None or ticket.status != TicketStatus.analisis_completo or not ticket.handoff:
            return None
        return Handoff.model_validate(ticket.handoff)


def ready_for_drafting(engine) -> list[str]:
    """The tickets waiting for part 2, the oldest first."""
    with Session(engine) as session:
        query = select(Ticket.ticket_id).where(Ticket.status == TicketStatus.analisis_completo).order_by(Ticket.created_at)
        return list(session.exec(query).all())
