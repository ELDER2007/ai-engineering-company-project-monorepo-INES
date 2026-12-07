"""The typed input and output of each tool."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

TicketStatus = Literal["open", "in_progress", "resolved", "discarded"]  # the values of the incident manager
TicketCategory = Literal["TECHNICAL", "BILLING", "ACCESS", "HR_QUERY", "COMPLAINT"]
Office = Literal["Valencia", "Miami"]
# found: there is data. not_found: the service answered and there is none. needs_id: nothing to look up. unavailable / timeout: no answer.
# no_client: the session has no client company, so no ticket may be shown (it fails closed).
Outcome = Literal["found", "not_found", "needs_id", "unavailable", "timeout", "no_client"]


class _Strict(BaseModel):
    model_config = ConfigDict(extra="forbid")


class TicketQuery(_Strict):
    """Input of the ticket tool: some tickets by id, or a search by status and category."""

    ticket_ids: list[str] = Field(default_factory=list, max_length=5)
    statuses: list[TicketStatus] = Field(default_factory=list)
    categories: list[TicketCategory] = Field(default_factory=list)
    search: bool = False  # a count or list was asked for, even without filters
    limit: int = Field(default=5, ge=1, le=20)


class Ticket(_Strict):
    """The fields of the incident list of the API: no description, no customer, no email."""

    id: str
    title: str
    category: TicketCategory
    status: TicketStatus
    origin: str
    branch: str
    created_at: str
    updated_at: str


class TicketResult(_Strict):
    outcome: Outcome
    tickets: list[Ticket] = Field(default_factory=list)
    missing: list[str] = Field(default_factory=list)  # ids asked for that do not exist
    total: int = 0  # of a search: how many match, which may be more than the tickets listed


class InventoryQuery(_Strict):
    """Input of the inventory tool: words naming the product, and optionally the office."""

    terms: list[str] = Field(default_factory=list, max_length=20)
    office: Office | None = None


class Product(_Strict):
    name: str
    sku: str
    office: Office
    current_stock: int
    minimum_stock: int


class InventoryResult(_Strict):
    outcome: Outcome
    products: list[Product] = Field(default_factory=list)
