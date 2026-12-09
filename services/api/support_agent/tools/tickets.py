"""Ticket tool: what the incident manager says NOW about some tickets, or how many match a search. Read only.

It calls the service layer of the incident manager (``get_incident`` and ``list_incidents``, what ``GET /api/incidents/{id}`` and ``GET /api/incidents``
use), without their cache. No token is needed in-process; the endpoint of the agent already requires a session.
"""

from __future__ import annotations

import logging

from .contracts import Ticket, TicketQuery, TicketResult
from .timeout import ToolTimeout, within

logger = logging.getLogger(__name__)
TICKET_TIMEOUT_SECONDS = 3.0


def _ticket(source) -> Ticket:
    data = source.model_dump(mode="json")
    return Ticket(**{name: data[name] for name in Ticket.model_fields})


def _read(query: TicketQuery) -> TicketResult:
    from incidents import incident_service as service

    if query.ticket_ids:
        found, missing = [], []
        for ticket_id in query.ticket_ids:
            try:
                found.append(_ticket(service.get_incident(ticket_id)))
            except service.IncidentNotFoundError:
                missing.append(ticket_id)
        return TicketResult(outcome="found" if found else "not_found", tickets=found, missing=missing, total=len(found))
    page = service.list_incidents(service.IncidentFilters(statuses=tuple(query.statuses), categories=tuple(query.categories)), page_size=query.limit)
    return TicketResult(outcome="found" if page.total else "not_found", tickets=[_ticket(item) for item in page.items], total=page.total)


def lookup_tickets(query: TicketQuery, timeout: float = TICKET_TIMEOUT_SECONDS) -> TicketResult:
    """Never raises: a failure or a timeout is an outcome, so the graph can take its fallback."""
    if not (query.ticket_ids or query.statuses or query.categories or query.search):
        return TicketResult(outcome="needs_id")
    try:
        return within(timeout, lambda: _read(query))
    except ToolTimeout:
        logger.error("Ticket tool: the incident manager did not answer in %s s", timeout)
        return TicketResult(outcome="timeout")
    except Exception as problem:  # noqa: BLE001 - whatever fails, the answer must not be invented
        logger.error("Ticket tool failed: %s", type(problem).__name__)
        return TicketResult(outcome="unavailable")
