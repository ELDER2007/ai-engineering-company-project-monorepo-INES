"""Ticket tool: what the incident manager says NOW about some tickets, or how many match a search. Read only.

It is a client of the company tools MCP server (``mcp_client.py``): the agent has no other way to the incident manager. It loads the tools the server offers to
it with ``langchain-mcp-adapters`` and uses ``get_incident`` and ``list_incidents``.
"""

from __future__ import annotations

import asyncio
import logging

from . import mcp_client
from .contracts import Ticket, TicketQuery, TicketResult
from .timeout import ToolTimeout, within

logger = logging.getLogger(__name__)
TICKET_TIMEOUT_SECONDS = 6.0  # token, MCP session, call and the server's own request to the incident manager


def _ticket(data: dict) -> Ticket:
    return Ticket(**{name: data[name] for name in Ticket.model_fields})  # only these: no description, no customer


async def _read(query: TicketQuery, timeout: float) -> TicketResult:
    async with mcp_client.company_tools(timeout) as call:
        if query.ticket_ids:
            found, missing = [], []
            for ticket_id in query.ticket_ids:
                try:
                    found.append(_ticket(await call("get_incident", {"incident_id": ticket_id})))
                except mcp_client.ToolRefused as refusal:
                    if refusal.code != "not_found":
                        raise
                    missing.append(ticket_id)
            return TicketResult(outcome="found" if found else "not_found", tickets=found, missing=missing, total=len(found))
        filters = {name: list(values) for name, values in (("status", query.statuses), ("category", query.categories)) if values}
        page = await call("list_incidents", {**filters, "limit": query.limit})
        return TicketResult(outcome="found" if page["total"] else "not_found", tickets=[_ticket(item) for item in page["items"]], total=page["total"])


def lookup_tickets(query: TicketQuery, timeout: float = TICKET_TIMEOUT_SECONDS) -> TicketResult:
    """Never raises: a failure or a timeout is an outcome, so the graph can take its fallback."""
    if not (query.ticket_ids or query.statuses or query.categories or query.search):
        return TicketResult(outcome="needs_id")
    try:
        return within(timeout, lambda: asyncio.run(_read(query, timeout)))
    except ToolTimeout:
        logger.error("Ticket tool: the incident manager did not answer in %s s", timeout)
        return TicketResult(outcome="timeout")
    except Exception as problem:  # noqa: BLE001 - whatever fails, the answer must not be invented
        logger.error("Ticket tool failed: %s", mcp_client.reason(problem))
        return TicketResult(outcome="unavailable")
