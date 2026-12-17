"""What the rest of the monorepo calls for part 2: start the drafting of a ticket, run it, and read what it left.

Like ``interface.py`` for part 1: the API and the scripts use only these functions, and the engine is given by the caller.
A ticket enters from ``analisis_completo`` (the handoff of part 1) and leaves in ``en_evaluación`` (every section passed) or in
``needs_human_review`` (at least one did not), with a ``DraftResult`` row that holds the handoff to part 3.
"""

import logging
import threading

from sqlmodel import Session, select, update

from data.pipelines.rfp_intake import llm
from data.pipelines.rfp_intake.draft_handoff import DraftHandoff, SectionOutcome
from data.pipelines.rfp_intake.handoff import Handoff
from data.pipelines.rfp_intake.agents import Model
from data.pipelines.rfp_intake.interface import _summary
from data.pipelines.rfp_intake.store import DepartmentSection, DraftResult, Ticket, TicketStatus, utcnow

__all__ = ["NotDraftable", "claim_for_drafting", "process_drafting", "get_draft_handoff", "ready_for_approval"]

logger = logging.getLogger(__name__)

_WORKING = (TicketStatus.generando_borrador, TicketStatus.en_evaluacion)


class NotDraftable(ValueError):
    """The ticket is not waiting for a draft: it is still being analysed, being drafted, or already in part 3."""


def claim_for_drafting(engine, ticket_id: str) -> dict | None:
    """Move a ticket to `generando_borrador`; the caller then runs ``process_drafting``. Returns None if there is no ticket.

    It takes a ticket whose analysis is complete, one whose drafting failed (it stopped with an error), and one that ended in
    `needs_human_review` (a person wants another try). The change is one conditional UPDATE: of two people clicking at once,
    only one starts the drafting.
    """
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        if ticket is None:
            return None
        waiting = (
            (Ticket.status == TicketStatus.analisis_completo)
            | (Ticket.status.in_(_WORKING) & Ticket.error.is_not(None))
            | (Ticket.status == TicketStatus.needs_human_review)
        )
        claimed = session.exec(
            update(Ticket)
            .where(Ticket.ticket_id == ticket_id, waiting, Ticket.handoff.is_not(None))
            .values(status=TicketStatus.generando_borrador, error=None, updated_at=utcnow())
        )
        if claimed.rowcount != 1:
            raise NotDraftable("Only a ticket with a complete analysis, or one whose drafting failed or needs review, can be drafted.")
        session.commit()
        return _summary(session.get(Ticket, ticket_id), None)


def process_drafting(engine, ticket_id: str, model: Model | None = None, max_iterations: int | None = None) -> str | None:
    """Draft and evaluate every section of a claimed ticket, and store the outcome. Returns the final status.

    It never raises for a failed run (it runs in the background): the reason is stored on the ticket, which keeps its status.
    Running it again replaces the earlier drafts, but only once it finishes: if it fails, the earlier drafts, their
    evaluations and their handoff to part 3 are put back.
    """
    previous = None
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        if ticket is None:
            return None
        if ticket.status != TicketStatus.generando_borrador or not ticket.handoff:
            return str(ticket.status)
        handoff = Handoff.model_validate(ticket.handoff)
        for old in session.exec(select(DraftResult).where(DraftResult.ticket_id == ticket_id)).all():
            previous = old.handoff
            session.delete(old)
        for row in session.exec(select(DepartmentSection).where(DepartmentSection.ticket_id == ticket_id)).all():
            row.draft_content, row.evaluation_results = None, None
            session.add(row)
        session.commit()

    store = _ProgressStore(engine, ticket_id)
    try:
        # Imported here: LangGraph is only needed to draft, not to serve the API. Inside the try: if it cannot be loaded the
        # ticket has to say that it failed, or it would look as being drafted for ever.
        from data.pipelines.rfp_intake import response_graph

        state = response_graph.build_graph(
            model or llm.complete, max_iterations or response_graph.MAX_ITERATIONS, store
        ).invoke({"handoff": handoff})
    except llm.ModelError as problem:
        store.close()
        return _fail(engine, ticket_id, f"falló el modelo de IA: {problem}", previous)
    except Exception:
        logger.exception("RFP drafting failed for ticket %s", ticket_id)
        store.close()
        return _fail(engine, ticket_id, "error inesperado al redactar el borrador", previous)

    try:
        return _save(engine, ticket_id, handoff, state["sections"], max_iterations or response_graph.MAX_ITERATIONS)
    except Exception:
        logger.exception("RFP drafting could not store the result of ticket %s", ticket_id)
        store.close()
        return _fail(engine, ticket_id, "no se pudo guardar el borrador", previous)


class _ProgressStore:
    """Keeps the database up to date while the graph runs, so the screen shows each draft as it is written. The branches of
    the departments run in parallel threads, hence the lock. A failure here is logged and never stops the drafting."""

    def __init__(self, engine, ticket_id: str):
        self.engine, self.ticket_id, self._lock, self._closed = engine, ticket_id, threading.Lock(), False

    def close(self) -> None:
        """The run failed: a branch that is still finishing must not write over what is stored from now on."""
        with self._lock:
            self._closed = True

    def __call__(self, event: str, department_id: str, payload: dict) -> None:
        try:
            with self._lock, Session(self.engine) as session:
                if self._closed:
                    return
                section = session.exec(
                    select(DepartmentSection).where(DepartmentSection.ticket_id == self.ticket_id, DepartmentSection.department_id == department_id)
                ).one()
                if event == "drafted":
                    section.draft_content = payload["draft"]
                    section.evaluation_results = {"in_progress": True, "iteration": payload["iteration"]}
                    session.exec(
                        update(Ticket)
                        .where(Ticket.ticket_id == self.ticket_id, Ticket.status == TicketStatus.generando_borrador)
                        .values(status=TicketStatus.en_evaluacion, updated_at=utcnow())
                    )
                else:
                    section.evaluation_results = {**payload["result"].model_dump(mode="json"), "in_progress": True}
                session.add(section)
                session.commit()
        except Exception:
            logger.exception("RFP drafting: could not store the progress of ticket %s", self.ticket_id)


def _fail(engine, ticket_id: str, reason: str, previous: dict | None) -> str:
    """Store why the run did not finish. ``previous`` is the handoff of the run before this one, if there was one: a person
    was waiting to review those drafts, so they come back as they were."""
    logger.warning("RFP ticket %s: the drafting did not finish: %s", ticket_id, reason)
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        if previous:
            result = DraftHandoff.model_validate(previous)
            _write_sections(session, ticket_id, result.sections)
            session.add(DraftResult(ticket_id=ticket_id, handoff=previous))
            ticket.status = TicketStatus.needs_human_review if result.needs_human_review else TicketStatus.en_evaluacion
        ticket.error, ticket.updated_at = reason[:500], utcnow()
        session.add(ticket)
        session.commit()
        return str(ticket.status)


def _write_sections(session: Session, ticket_id: str, sections: list[SectionOutcome]) -> None:
    for outcome in sections:
        row = session.exec(
            select(DepartmentSection).where(DepartmentSection.ticket_id == ticket_id, DepartmentSection.department_id == outcome.department_id)
        ).one()
        row.draft_content = outcome.draft_content
        # The EvaluationResult of the last draft, with how the loop ended next to it.
        row.evaluation_results = {
            **outcome.evaluation.model_dump(mode="json"),
            "status": outcome.status,
            "iterations": outcome.iterations,
            "stopped_early": outcome.stopped_early,
            "history": [found.model_dump(mode="json") for found in outcome.history],
        }
        session.add(row)


def _save(engine, ticket_id: str, handoff: Handoff, sections: list[SectionOutcome], max_iterations: int) -> str:
    """Sections, ticket status and the handoff to part 3 change together or not at all."""
    with Session(engine) as session:
        ticket = session.get(Ticket, ticket_id)
        _write_sections(session, ticket_id, sections)
        review = [outcome.department_id for outcome in sections if outcome.status == "needs_human_review"]
        result = DraftHandoff(
            ticket_id=ticket_id,
            rfp_id=ticket.rfp_id,
            currency=handoff.currency,
            client_name=handoff.metadata.client_name,
            sections=sections,
            needs_human_review=review,
            max_iterations=max_iterations,
        )
        session.add(DraftResult(ticket_id=ticket_id, handoff=result.model_dump(mode="json")))
        ticket.status = TicketStatus.needs_human_review if review else TicketStatus.en_evaluacion
        ticket.error, ticket.updated_at = None, utcnow()
        session.add(ticket)
        session.commit()
        # Only ids and outcomes: never the text of the proposal, which holds client data.
        logger.info("RFP ticket %s: drafted, %s", ticket_id, ticket.status)
        return str(ticket.status)


def get_draft_handoff(engine, ticket_id: str) -> DraftHandoff | None:
    """What part 3 needs: per department, the draft and its structured evaluation. None until the drafting has finished."""
    with Session(engine) as session:
        row = session.get(DraftResult, ticket_id)
        return DraftHandoff.model_validate(row.handoff) if row else None


def ready_for_approval(engine) -> list[str]:
    """The tickets whose drafting has finished and wait for part 3, the oldest first."""
    with Session(engine) as session:
        query = (
            select(Ticket.ticket_id)
            .join(DraftResult, DraftResult.ticket_id == Ticket.ticket_id)
            .where(Ticket.status.in_([TicketStatus.en_evaluacion, TicketStatus.needs_human_review]))
            .order_by(Ticket.created_at)
        )
        return list(session.exec(query).all())
