"""What the tools return. Same field names and values as the company API. Only what each task needs: no customer email and no history."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Category = Literal["TECHNICAL", "BILLING", "ACCESS", "HR_QUERY", "COMPLAINT"]  # the values of packages/shared/incidents/contract.json
Status = Literal["open", "in_progress", "resolved", "discarded"]
Origin = Literal["customer", "branch", "internal"]
Office = Literal["Valencia", "Miami"]
AssetCategory = Literal["hardware", "peripherals", "office_supplies", "training_materials"]


class _Fields(BaseModel):
    model_config = ConfigDict(extra="ignore")


class IncidentSummary(_Fields):
    id: str = Field(description="Ticket id, for example NXV-000054")
    title: str
    category: Category
    status: Status
    origin: Origin
    branch: str
    created_at: str
    updated_at: str


class Incident(IncidentSummary):
    description: str
    client_company: str | None = None
    agent_id: str | None = None
    satisfaction_score: int | None = Field(default=None, description="1 to 5, only on resolved tickets")
    discard_reason: str | None = None
    allowed_transitions: list[Status] = Field(description="The statuses this ticket may move to now")
    editable: bool = Field(description="Whether update_incident is accepted")


class IncidentList(_Fields):
    items: list[IncidentSummary]
    total: int = Field(description="All the tickets that match, not only those returned")


class Product(_Fields):
    id: int = Field(description="The product_id of inventory_products")
    name: str
    sku: str
    category: AssetCategory
    office: Office
    current_stock: int = Field(description="Units in stock now")
    minimum_stock: int = Field(description="Below this the product should be reordered")


class ProductList(_Fields):
    items: list[Product]
    total: int
