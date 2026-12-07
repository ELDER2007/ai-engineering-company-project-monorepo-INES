"""The tools of the server: one task each, with the permission it needs. Their descriptions are what an external agent reads to use them."""

from __future__ import annotations

import logging
import re
import time
from typing import Annotated

from fastmcp import FastMCP
from fastmcp.exceptions import NotFoundError, ValidationError
from fastmcp.server.middleware import Middleware
from mcpauth import MCPAuth
from pydantic import Field, StringConstraints

from . import audit, errors
from .access import TOOL_SCOPES, ShowOnlyAllowedTools
from .api import IncidentsApi, InventoryApi
from .models import AssetCategory, Category, Incident, IncidentList, Office, Origin, ProductList, Status

INVENTORY_TOOL = "inventory_products"
INVENTORY_ARGUMENTS = frozenset({"operation", "office", "category", "product_id"})
READ_ONLY_MESSAGE = "The inventory is read only through this server: products and stock cannot be created, changed or deleted. Nothing was modified."
# a call that tries to write the inventory: by the name of a tool that does not exist (create_product, update_stock...)
_INVENTORY_WRITE = re.compile(r"^(?:create|add|new|update|edit|set|adjust|modify|change|delete|remove|register|insert)_\w*(?:inventory|stock|product|asset|order)\w*$")
_ID = r"^NXV-\d{6}$"

IncidentId = Annotated[str, Field(pattern=_ID, description="Ticket id, for example NXV-000054")]
# the content of a ticket: the field names of the company API and the limits of packages/shared/incidents/contract.json, so a client knows them before calling.
# Used as Annotated[str, X] when required and Annotated[str | None, X] when optional
def _text(description: str, lowest: int, highest: int) -> tuple:
    return (StringConstraints(strip_whitespace=True, min_length=lowest, max_length=highest), Field(description=f"{description}. {lowest} to {highest} characters"))


TITLE = _text("Short subject of the ticket", 3, 120)
DESCRIPTION = _text("What happens, in full", 5, 1000)
BRANCH = _text("Branch it comes from; 'central' when it does not apply. A ticket of origin 'branch' must name a real one", 1, 60)
CLIENT_COMPANY = _text("Client company concerned, if any", 1, 120)
DISCARD_REASON = _text("Why it is discarded: required when status is discarded", 5, 300)
CATEGORY = Field(description="Kind of problem")
ORIGIN = Field(description="Who raised it: a customer, a branch or someone internal")
AGENT_ID = Field(pattern=r"^AGT-\d{2}$", description="Support agent in charge, for example AGT-08")
CUSTOMER_EMAIL = Field(description="Email address of the customer; stored in the ticket, never returned by these tools", json_schema_extra={"format": "email"})


def _require(auth: MCPAuth, scope: str) -> None:
    """Second check, inside the tool: access.py already refused the request with a 403."""
    info = auth.auth_info
    if info is None or scope not in info.scopes:
        raise errors.CompanyToolError(errors.MISSING_SCOPES, f"this tool needs the permission '{scope}', which the token does not carry")


def _blank(value) -> bool:
    if isinstance(value, list):
        return all(_blank(item) for item in value)
    return value is None or (isinstance(value, str) and not value.strip())


class IgnoreEmptyOptionals(Middleware):
    """A form sends the optional fields a person leaves blank as empty text (MCP Playground does): they count as not given.
    Only the optional arguments the tool declares: a required one, or one that does not exist, is judged as it came."""

    async def on_call_tool(self, context, call_next):
        arguments = context.message.arguments
        tool = await context.fastmcp_context.fastmcp.get_tool(context.message.name) if arguments else None
        if tool is not None:
            optional = set(tool.parameters.get("properties", {})) - set(tool.parameters.get("required", []))
            for name in [name for name, value in arguments.items() if name in optional and _blank(value)]:
                del arguments[name]
        return await call_next(context)


class RefuseInventoryWrites(Middleware):
    """Says NO, explicitly, to any attempt to change the inventory: also to one made through a tool or an argument that does not exist."""

    async def on_call_tool(self, context, call_next):
        name, arguments = context.message.name, set(context.message.arguments or {})
        if _INVENTORY_WRITE.match(name) or (name == INVENTORY_TOOL and not arguments <= INVENTORY_ARGUMENTS):
            raise errors.CompanyToolError(errors.READ_ONLY, READ_ONLY_MESSAGE)
        return await call_next(context)


class TraceCalls(Middleware):
    """Every call leaves one line in the log, and every failure reaches the client with a code: never the library's own text, which repeats what was sent."""

    def __init__(self, auth: MCPAuth):
        self._auth = auth

    async def on_call_tool(self, context, call_next):
        name, arguments = context.message.name, context.message.arguments or {}
        target = next((value for key, value in arguments.items() if key in ("incident_id", "product_id") and re.match(rf"{_ID}|^\d{{1,9}}$", str(value))), None)
        started, result = time.monotonic(), "cancelled"
        try:
            answer = await call_next(context)
            result = "ok"
            if target is None and isinstance(answer.structured_content, dict):
                target = answer.structured_content.get("id")  # the ticket just created
            return answer
        except errors.CompanyToolError as problem:
            result = problem.code
            raise
        except ValidationError as problem:  # the arguments do not fit the tool's schema: which one and why, never the value
            result = errors.INVALID_INPUT
            found = getattr(problem.__cause__, "errors", None)
            detail = "; ".join(f"{'.'.join(str(part) for part in item['loc'])}: {item['msg']}" for item in found()) if found else "an argument is missing or not accepted"
            raise errors.CompanyToolError(result, detail) from None
        except NotFoundError:
            result = errors.UNKNOWN_TOOL
            raise errors.CompanyToolError(result, "there is no tool with that name; ask for them with tools/list") from None
        except Exception as problem:
            result = errors.INTERNAL
            logging.getLogger("nexova.mcp").error("unexpected %s inside a tool", type(problem.__cause__ or problem).__name__)
            raise errors.CompanyToolError(result, "the server could not complete the call") from None
        finally:
            info = self._auth.auth_info
            audit.record(tool=name, client=info and info.client_id, subject=info and info.subject, result=result, target=target,
                         milliseconds=(time.monotonic() - started) * 1000)


def register(mcp: FastMCP, auth: MCPAuth, incidents: IncidentsApi, inventory: InventoryApi) -> None:
    mcp.add_middleware(TraceCalls(auth))  # the first one: it sees what the others refuse
    mcp.add_middleware(ShowOnlyAllowedTools(auth))
    mcp.add_middleware(IgnoreEmptyOptionals())
    mcp.add_middleware(RefuseInventoryWrites())
    read = {"readOnlyHint": True, "openWorldHint": False}

    @mcp.tool(annotations=read)
    async def get_incident(incident_id: IncidentId) -> Incident:
        """Current data of one ticket of the Incidents Manager: status, category, origin, dates, description and which status it may move to next.

        Permission: incidents:read. Errors: not_found, missing_required_scopes, upstream_auth, upstream_unavailable.
        """
        _require(auth, TOOL_SCOPES["get_incident"])
        return Incident(**await incidents.get(incident_id))

    @mcp.tool(annotations=read)
    async def list_incidents(
        status: Annotated[list[Status] | None, Field(description="Only tickets in any of these statuses, for example [\"open\", \"in_progress\"]")] = None,
        category: Annotated[list[Category] | None, Field(description="Only tickets of any of these categories")] = None,
        limit: Annotated[int, Field(ge=1, le=20, description="How many tickets to return at most")] = 10,
        client_company: Annotated[str | None, Field(description="Only tickets of this client company (the API matches names that contain it, so read each ticket with get_incident to see its exact client_company)", min_length=1, max_length=120)] = None,
    ) -> IncidentList:
        """Search tickets by status, category and client company, the newest first. ``total`` counts all that match; ``items`` holds at most ``limit``.

        Permission: incidents:read. Errors: missing_required_scopes, upstream_auth, upstream_unavailable.
        """
        _require(auth, TOOL_SCOPES["list_incidents"])
        params = {key: value for key, value in (("status", status), ("category", category), ("client_company", client_company)) if value} | {"page_size": limit}
        return IncidentList(**await incidents.list(params))

    @mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": False, "idempotentHint": False, "openWorldHint": False})
    async def create_incident(
        title: Annotated[str, *TITLE], description: Annotated[str, *DESCRIPTION], category: Annotated[Category, CATEGORY], origin: Annotated[Origin, ORIGIN],
        branch: Annotated[str, *BRANCH], client_company: Annotated[str | None, *CLIENT_COMPANY] = None, agent_id: Annotated[str | None, AGENT_ID] = None,
        customer_email: Annotated[str | None, CUSTOMER_EMAIL] = None,
    ) -> Incident:
        """Open a NEW ticket. It always starts as ``open``. Calling it twice opens two tickets.

        Permission: incidents:write. Errors: invalid_input (says which field), missing_required_scopes, upstream_auth, upstream_unavailable.
        """
        _require(auth, TOOL_SCOPES["create_incident"])
        fields = {"title": title, "description": description, "category": category, "origin": origin, "branch": branch,
                  "client_company": client_company, "agent_id": agent_id, "customer_email": customer_email}
        return Incident(**await incidents.create({key: value for key, value in fields.items() if value is not None}))

    @mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True, "idempotentHint": True, "openWorldHint": False})
    async def update_incident(
        incident_id: IncidentId, title: Annotated[str | None, *TITLE] = None, description: Annotated[str | None, *DESCRIPTION] = None,
        category: Annotated[Category | None, CATEGORY] = None, origin: Annotated[Origin | None, ORIGIN] = None, branch: Annotated[str | None, *BRANCH] = None,
        client_company: Annotated[str | None, *CLIENT_COMPANY] = None, agent_id: Annotated[str | None, AGENT_ID] = None,
        customer_email: Annotated[str | None, CUSTOMER_EMAIL] = None,
    ) -> Incident:
        """Change the CONTENT of a ticket (only the fields given). It cannot change the status: use change_incident_status. Only open or in_progress tickets can be edited.

        Permission: incidents:write. Errors: invalid_input, not_found, conflict (the ticket is closed), missing_required_scopes, upstream_auth, upstream_unavailable.
        """
        _require(auth, TOOL_SCOPES["update_incident"])
        fields = {"title": title, "description": description, "category": category, "origin": origin, "branch": branch,
                  "client_company": client_company, "agent_id": agent_id, "customer_email": customer_email}
        changes = {key: value for key, value in fields.items() if value is not None}
        if not changes:
            raise errors.CompanyToolError(errors.INVALID_INPUT, "give at least one field to change")
        return Incident(**await incidents.update(incident_id, changes))

    @mcp.tool(annotations={"readOnlyHint": False, "destructiveHint": True, "idempotentHint": False, "openWorldHint": False})
    async def change_incident_status(
        incident_id: IncidentId, status: Annotated[Status, Field(description="The new status; it must be one of the ticket's allowed_transitions")],
        satisfaction_score: Annotated[int | None, Field(ge=1, le=5, description="Optional, only when status is resolved")] = None,
        discard_reason: Annotated[str | None, *DISCARD_REASON] = None,
    ) -> Incident:
        """Move a ticket through its life cycle. Allowed: open -> in_progress or discarded; in_progress -> resolved, open or discarded; resolved or discarded -> open.

        Permission: incidents:write. Errors: not_found, conflict (move not allowed, the message lists the allowed ones), invalid_input,
        missing_required_scopes, upstream_auth, upstream_unavailable.
        """
        _require(auth, TOOL_SCOPES["change_incident_status"])
        change = {"status": status, "satisfaction_score": satisfaction_score, "discard_reason": discard_reason}
        return Incident(**await incidents.change_status(incident_id, {key: value for key, value in change.items() if value is not None}))

    @mcp.tool(name=INVENTORY_TOOL, annotations=read)
    async def inventory_products(
        operation: Annotated[str, Field(description="Only 'read' is accepted. Anything else is refused with the error read_only")] = "read",
        office: Annotated[Office | None, Field(description="Only products of this office")] = None,
        category: Annotated[AssetCategory | None, Field(description="Only products of this category")] = None,
        product_id: Annotated[int | None, Field(ge=1, description="One product by its id; office and category are then ignored")] = None,
    ) -> ProductList:
        """LOOK UP (never change) the products of the inventory and their current stock, by office, category or id.

        This tool cannot create, update or delete anything: any such attempt is refused with the error read_only.
        Permission: inventory:read. Errors: read_only, not_found, missing_required_scopes, upstream_auth, upstream_unavailable.
        """
        _require(auth, TOOL_SCOPES[INVENTORY_TOOL])
        if operation != "read":
            raise errors.CompanyToolError(errors.READ_ONLY, READ_ONLY_MESSAGE)
        if product_id is not None:
            items = [await inventory.product(product_id)]
        else:
            items = await inventory.products({key: value for key, value in (("office", office), ("category", category)) if value})
        return ProductList(items=items, total=len(items))
