"""RFP tickets: upload (answers at once, the analysis runs in the background), status, and the drafting of the proposal sections.

Only staff (``admin`` or ``manager``): an RFP holds data of a client, and anybody can sign up as ``user``.
"""

from __future__ import annotations

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, UploadFile, status
from fastapi.concurrency import run_in_threadpool

from auth.dependencies import CurrentUser, get_current_user
from data.pipelines.rfp_intake import interface, response_interface
from data.pipelines.rfp_intake.draft_handoff import DraftHandoff
from data.pipelines.rfp_intake.interface import init_tables, mark_interrupted
from inventory.database import get_engine
from users.schemas import Role

from .schemas import TicketAccepted, TicketDetail, TicketSummary


def staff_only(current: CurrentUser) -> None:
    if current.role not in (Role.admin, Role.manager):
        raise HTTPException(status.HTTP_403_FORBIDDEN, detail="Only admins and managers can work with RFPs")


def get_rfp_engine():
    """The SQL engine of the inventory (``DATABASE_URL``). A dependency so tests can use a throw-away database."""
    return get_engine()


def get_model():
    """None means the configured model. Tests replace it with a scripted one."""
    return None


__all__ = ["router", "init_tables", "mark_interrupted", "get_rfp_engine", "get_model"]

router = APIRouter(prefix="/rfp", tags=["rfp"], dependencies=[Depends(get_current_user), Depends(staff_only)])


@router.post("/tickets", response_model=TicketAccepted, status_code=status.HTTP_202_ACCEPTED)
async def upload_rfp(
    file: UploadFile,
    background: BackgroundTasks,
    user: CurrentUser,
    engine=Depends(get_rfp_engine),
    model=Depends(get_model),
) -> TicketAccepted:
    if file.size is not None and file.size > interface.MAX_PDF_BYTES:
        raise HTTPException(413, detail="The PDF is too large.")
    content = await file.read(interface.MAX_PDF_BYTES + 1)
    try:
        # In a thread: it writes the file and the database, which would otherwise stop every other request.
        ticket = await run_in_threadpool(interface.create_ticket, engine, file.filename or "", content, str(user.id))
    except interface.InvalidUpload as problem:
        raise HTTPException(413 if problem.too_large else 422, detail=str(problem)) from problem
    background.add_task(interface.process_ticket, engine, ticket["ticket_id"], model)
    return TicketAccepted(**ticket)


@router.post("/tickets/{ticket_id}/retry", response_model=TicketAccepted, status_code=status.HTTP_202_ACCEPTED)
def retry_rfp(ticket_id: str, background: BackgroundTasks, engine=Depends(get_rfp_engine), model=Depends(get_model)) -> TicketAccepted:
    """Analyse again a ticket whose analysis failed, or one that was discarded and a person says is an RFP."""
    try:
        ticket = interface.claim_for_retry(engine, ticket_id)
    except interface.NotRetriable as problem:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(problem)) from problem
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    background.add_task(interface.process_ticket, engine, ticket_id, model)
    return TicketAccepted(**ticket)


@router.post("/tickets/{ticket_id}/draft", response_model=TicketAccepted, status_code=status.HTTP_202_ACCEPTED)
def draft_rfp(ticket_id: str, background: BackgroundTasks, engine=Depends(get_rfp_engine), model=Depends(get_model)) -> TicketAccepted:
    """Part 2: write and evaluate the proposal section of every department of a ticket whose analysis is complete (or whose
    drafting failed, or ended needing a person). The drafting runs in the background; the ticket shows its progress."""
    try:
        ticket = response_interface.claim_for_drafting(engine, ticket_id)
    except response_interface.NotDraftable as problem:
        raise HTTPException(status.HTTP_409_CONFLICT, detail=str(problem)) from problem
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    background.add_task(response_interface.process_drafting, engine, ticket_id, model)
    return TicketAccepted(**ticket)


@router.get("/tickets/{ticket_id}/draft-handoff", response_model=DraftHandoff)
def get_draft_handoff(ticket_id: str, engine=Depends(get_rfp_engine)) -> DraftHandoff:
    """What part 3 reads: per department, the draft and its structured evaluation."""
    found = response_interface.get_draft_handoff(engine, ticket_id)
    if found is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="The ticket has no finished draft")
    return found


@router.get("/tickets", response_model=list[TicketSummary])
def list_rfps(engine=Depends(get_rfp_engine)) -> list[TicketSummary]:
    return interface.list_tickets(engine)


@router.get("/tickets/{ticket_id}", response_model=TicketDetail)
def get_rfp(ticket_id: str, engine=Depends(get_rfp_engine)) -> TicketDetail:
    ticket = interface.get_ticket(engine, ticket_id)
    if ticket is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Ticket not found")
    return ticket
