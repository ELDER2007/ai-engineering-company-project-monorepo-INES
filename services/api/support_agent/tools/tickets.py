"""Ticket tool: what the incident manager says NOW about some tickets, or how many match a search. Read only.

It is a client of the company tools MCP server (``mcp_client.py``): the agent has no other way to the incident manager. It loads the tools the server offers to
it with ``langchain-mcp-adapters`` and uses ``get_incident`` and ``list_incidents``.
"""

from __future__ import annotations

import asyncio
import logging

from pydantic import ValidationError

from ..guardrails import events, sanitize
from . import mcp_client
from .contracts import Ticket, TicketQuery, TicketResult
from .timeout import ToolTimeout, within

logger = logging.getLogger(__name__)
TICKET_TIMEOUT_SECONDS = 6.0  # token, MCP session, call and the server's own request to the incident manager
MAX_SCOPED_LIST = 20  # tickets read to find the ones of the session's company


REMOVED_TEXT = "(texto retirado por seguridad)"
_FREE_TEXT = ("title", "branch")  # written by people: the rest are ids, dates and fixed values


def _as_data(value):
    """Text that comes from a tool is data: if a sentence in it reads as an order (``sanitize``), the whole text is replaced, not just cut."""
    if not isinstance(value, str):
        return value
    cleaned, removed = sanitize.clean_text(value)
    if removed or (value.strip() and not cleaned):
        events.record("tools", "sanitized", "sanitized", max(removed, 1))
        return REMOVED_TEXT
    return cleaned


def _ticket(data: dict) -> Ticket:
    fields = {name: data[name] for name in Ticket.model_fields}  # only these: no description, no customer
    return Ticket(**{name: _as_data(value) if name in _FREE_TEXT else value for name, value in fields.items()})


def _same_company(data: dict, client: str | None) -> bool:
    """Is this ticket of the session's company? ``None`` means no scoping (a run without a signed-in customer). A ticket with no company belongs to nobody."""
    if client is None:
        return True
    return bool(data.get("client_company")) and _fold(data["client_company"]) == _fold(client)


def _fold(name: str) -> str:
    return " ".join(name.casefold().split())


async def _read(query: TicketQuery, timeout: float, client: str | None) -> TicketResult:
    async with mcp_client.company_tools(timeout) as call:
        if query.ticket_ids:
            found, missing = [], []
            for ticket_id in query.ticket_ids:
                try:
                    data = await call("get_incident", {"incident_id": ticket_id})
                except mcp_client.ToolRefused as refusal:
                    if refusal.code != "not_found":
                        raise
                    missing.append(ticket_id)
                    continue
                ticket = _ticket(data)  # first the shape: a reply with fields missing is a failure of the tool, not "no such ticket"
                if _same_company(data, client):
                    found.append(ticket)
                else:
                    missing.append(ticket_id)  # of another company: it is answered exactly as one that does not exist, so nobody learns it is there
            return TicketResult(outcome="found" if found else "not_found", tickets=found, missing=missing, total=len(found))
        filters = {name: list(values) for name, values in (("status", query.statuses), ("category", query.categories)) if values}
        if client is None:
            page = await call("list_incidents", {**filters, "limit": query.limit})
            return TicketResult(outcome="found" if page["total"] else "not_found", tickets=[_ticket(item) for item in page["items"]], total=page["total"])
        # the server filters by "contains" and its list does not carry the company: each ticket is read, and only those of exactly this company are kept
        page = await call("list_incidents", {**filters, "client_company": client, "limit": MAX_SCOPED_LIST})
        mine = []
        for item in page["items"]:
            data = await call("get_incident", {"incident_id": item["id"]})
            ticket = _ticket(data)
            if _same_company(data, client):
                mine.append(ticket)
        total = len(mine) if page["total"] <= len(page["items"]) else page["total"]  # more than one page: the server's count, which may include a similar name
        return TicketResult(outcome="found" if mine else "not_found", tickets=mine[: query.limit], total=total)


def lookup_tickets(query: TicketQuery, timeout: float = TICKET_TIMEOUT_SECONDS, client: str | None = None) -> TicketResult:
    """Never raises: a failure or a timeout is an outcome, so the graph can take its fallback.

    ``client`` is the company of the signed-in customer: only its tickets come back. ``""`` (a customer with no company) shows none; ``None`` is a run
    with no customer at all (the internal use), where nothing is scoped.
    """
    if client == "":
        return TicketResult(outcome="no_client")
    if not (query.ticket_ids or query.statuses or query.categories or query.search):
        return TicketResult(outcome="needs_id")
    try:
        return within(timeout, lambda: asyncio.run(_read(query, timeout, client)))
    except ToolTimeout:
        logger.error("Ticket tool: the incident manager did not answer in %s s", timeout)
        return TicketResult(outcome="timeout")
    except Exception as problem:  # noqa: BLE001 - whatever fails, the answer must not be invented
        logger.error("Ticket tool failed: %s", mcp_client.reason(problem))
        if isinstance(problem, (KeyError, TypeError, AttributeError, ValidationError)):  # a reply that is not the shape of the contract (missing fields, not an object)
            events.record("tools", "tool_malformed", "fallback")
        return TicketResult(outcome="unavailable")
