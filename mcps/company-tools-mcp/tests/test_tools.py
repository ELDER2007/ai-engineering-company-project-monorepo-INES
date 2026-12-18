"""The tools from end to end: MCP client -> this server (made-up OAuth) -> the REAL company API, started apart with throw-away data.

The API runs with its own Python: NEXOVA_API_PYTHON if set, otherwise ``uv run --project ../../services/api``.
"""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import secrets
import shutil
import subprocess
import time
from pathlib import Path

import httpx
import pytest
from fastmcp import Client
from mcp.shared.exceptions import MCPError

from company_tools_mcp import api as company_api
from company_tools_mcp import errors
from company_tools_mcp import settings as configuration
from company_tools_mcp.access import TOOL_SCOPES
from company_tools_mcp.server import authorization_server, build_app
from helpers import Provider, free_port, running, token

REPO = Path(__file__).resolve().parents[3]
CONTRACT = json.loads((REPO / "packages/shared/incidents/contract.json").read_text(encoding="utf-8"))
EMAIL, PASSWORD = "mcp-server@example.com", secrets.token_urlsafe(18)
ALL = "incidents:read incidents:write inventory:read"
TOOLS = {"get_incident", "list_incidents", "create_incident", "update_incident", "change_incident_status", "inventory_products"}
TICKET = {"title": "El portal no deja entrar", "description": "La sede de Miami no puede iniciar sesión.", "category": "ACCESS", "origin": "internal", "branch": "central"}


@pytest.fixture(scope="module")
def company(tmp_path_factory):
    """services/api on its own port. Every variable its .env could give is set here first, so nothing real is ever reached."""
    data, port = tmp_path_factory.mktemp("company"), free_port()
    environment = {key: os.environ[key] for key in ("PATH", "HOME") if key in os.environ}
    environment |= dict.fromkeys(("DATABASE_URL", "TELEMETRY_DATABASE_URL", "REPORTING_DATABASE_URL", "LLM_BASE_URL", "LLM_API_KEY", "EMBEDDING_MODEL_ID", "GENERATION_MODEL_ID"), "")
    environment |= {"DATA_DIR": str(data), "SECRET_KEY": secrets.token_hex(32), "ACCESS_TOKEN_EXPIRE_MINUTES": "30", "AUTH_INITIAL_EMAIL": EMAIL,
                    "AUTH_INITIAL_PASSWORD": PASSWORD, "PIPELINE_ENV_FILE": "/nonexistent/.env", "PYTHONDONTWRITEBYTECODE": "1"}
    python = os.environ.get("NEXOVA_API_PYTHON")
    command = [python] if python else [shutil.which("uv") or str(Path.home() / ".local/bin/uv"), "run", "--project", str(REPO / "services/api"), "python"]
    log = data / "api.log"
    with log.open("w") as output:
        process = subprocess.Popen([*command, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(port)], cwd=REPO / "services/api",
                                   env=environment, stdout=output, stderr=subprocess.STDOUT)
    base = f"http://127.0.0.1:{port}"
    try:
        deadline = time.monotonic() + 120
        while True:
            assert process.poll() is None and time.monotonic() < deadline, log.read_text()[-3000:]
            try:
                signed = httpx.post(f"{base}/auth/login", data={"username": EMAIL, "password": PASSWORD}, timeout=5)
                break
            except httpx.HTTPError:
                time.sleep(0.2)
        direct = httpx.Client(base_url=base, headers={"Authorization": f"Bearer {signed.json()['access_token']}"}, timeout=20)
        product = direct.post("/inventory/products", json={"name": "Ratón de prueba", "sku": "NXV-TEST-001", "category": "peripherals", "office": "Miami", "minimum_stock": 2})
        assert product.status_code == 201, product.text
        yield {"base": base, "direct": direct, "log": log, "product": product.json()}
    finally:
        process.terminate()
        process.wait(timeout=20)


def mcp_server(api_url: str, password: str = PASSWORD):
    """This server, pointed at a company API. Returns what a client needs to call it."""
    provider, port = Provider(), free_port()
    resource = f"http://127.0.0.1:{port}/mcp"
    settings = configuration.load({"MCP_AUTH_ISSUER": provider.issuer, "MCP_RESOURCE_URL": resource, "MCP_PORT": str(port), "NEXOVA_API_URL": api_url,
                                   "NEXOVA_API_EMAIL": EMAIL, "NEXOVA_API_PASSWORD": password})
    return provider, port, build_app(settings, authorization_server(settings)), {"issuer": provider.issuer, "resource": resource}


@pytest.fixture(scope="module")
def server(company):
    provider, port, app, where = mcp_server(company["base"])
    with running(app, port):
        yield where
    provider.http.shutdown()


def call(server, tool: str, arguments: dict | None = None, scopes: str = ALL):
    """(data, None) if it worked, (None, error code) if not; the whole error text is kept in ``call.message``."""

    async def ask():
        async with Client(server["resource"], auth=token(server, scope=scopes)) as client:
            return await client.call_tool(tool, arguments or {}, raise_on_error=False)

    try:
        result = asyncio.run(ask())
    except MCPError as refusal:  # refused before reaching the tool (401, 403)
        call.message = refusal.error.message
        return None, refusal.error.data["error"]
    if not result.is_error:
        return result.structured_content, None
    text = result.content[0].text
    problem = json.loads(text[text.index("{"):])
    call.message = problem["message"]
    return None, problem["error"]


def create(server, **changes) -> dict:
    data, error = call(server, "create_incident", TICKET | changes)
    assert error is None, call.message
    return data


def tickets(company) -> int:
    return company["direct"].get("/api/incidents").json()["total"]


def writes(company, path: str) -> list[str]:
    return [line for line in company["log"].read_text().splitlines() if any(f" {verb} {path}" in line for verb in ("POST", "PATCH", "PUT", "DELETE"))]


def test_an_external_agent_can_discover_every_tool_its_inputs_and_its_outputs(server):
    async def listed():
        async with Client(server["resource"], auth=token(server, scope=ALL)) as client:
            return {tool.name: tool for tool in await client.list_tools()}

    found = asyncio.run(listed())
    assert set(found) == TOOLS
    for tool in found.values():
        assert "Permission: " in tool.description and "Errors: " in tool.description
        shown = tool.model_dump(by_alias=True)
        assert shown["inputSchema"]["type"] == "object" and shown["outputSchema"]["properties"]
        assert all(field.get("description") for field in shown["inputSchema"]["properties"].values()), tool.name  # every input is explained
        known = {value for name, value in vars(errors).items() if name.isupper() and isinstance(value, str)}
        named = re.sub(r"\([^)]*\)", "", tool.description.split("Errors: ")[1].split("\n\n")[0]).replace("\n", " ").rstrip(". ")
        assert {code.strip() for code in named.split(",")} <= known, (tool.name, named)  # no code the server never sends


def test_the_values_offered_are_exactly_those_of_the_company_contract(server):
    async def listed():
        async with Client(server["resource"], auth=token(server, scope=ALL)) as client:
            return {tool.name: tool.model_dump(by_alias=True) for tool in await client.list_tools()}

    found = asyncio.run(listed())
    asked = found["create_incident"]["inputSchema"]["properties"]
    assert asked["category"]["enum"] == CONTRACT["categories"] and asked["origin"]["enum"] == CONTRACT["origins"]
    assert found["change_incident_status"]["inputSchema"]["properties"]["status"]["enum"] == CONTRACT["statuses"]
    assert found["create_incident"]["outputSchema"]["properties"]["status"]["enum"] == CONTRACT["statuses"]
    assert set(asked) == {"title", "description", "category", "origin", "branch", "client_company", "agent_id", "customer_email"}  # IncidentCreate


def test_the_limits_of_every_field_can_be_read_before_calling_and_are_those_of_the_contract(server):
    async def listed():
        async with Client(server["resource"], auth=token(server, scope=ALL)) as client:
            return {tool.name: tool.model_dump(by_alias=True)["inputSchema"]["properties"] for tool in await client.list_tools()}

    def said(field: dict) -> dict:  # an optional field keeps its limits next to its text branch
        return next((branch for branch in field.get("anyOf", []) if branch.get("type") == "string"), field)

    found, limits = asyncio.run(listed()), CONTRACT["limits"]
    lengths = {"title": (limits["titleMin"], limits["titleMax"]), "description": (limits["descriptionMin"], limits["descriptionMax"]),
               "branch": (1, limits["branchMax"]), "client_company": (1, limits["clientCompanyMax"])}
    for tool in ("create_incident", "update_incident"):
        for name, (lowest, highest) in lengths.items():
            shown = said(found[tool][name])
            assert (shown.get("minLength"), shown.get("maxLength")) == (lowest, highest), (tool, name, found[tool][name])
        assert said(found[tool]["agent_id"])["pattern"] == CONTRACT["patterns"]["agentId"]
    assert found["get_incident"]["incident_id"]["pattern"] == CONTRACT["patterns"]["id"]
    reason = said(found["change_incident_status"]["discard_reason"])
    assert (reason["minLength"], reason["maxLength"]) == (limits["discardReasonMin"], limits["discardReasonMax"])
    score = next(branch for branch in found["change_incident_status"]["satisfaction_score"]["anyOf"] if branch.get("type") == "integer")
    assert (score["minimum"], score["maximum"]) == (limits["scoreMin"], limits["scoreMax"])


def test_a_ticket_is_created_read_edited_and_taken_through_its_life_cycle(server, company):
    made = create(server, customer_email="persona@example.com")
    path = f"/api/incidents/{made['id']}"
    assert made["status"] == "open" and made["editable"] is True and made["allowed_transitions"] == CONTRACT["transitions"]["open"]
    assert "customer_email" not in made and "history" not in made  # not needed to manage it
    assert call(server, "get_incident", {"incident_id": made["id"]})[0] == made
    with_company = call(server, "update_incident", {"incident_id": made["id"], "client_company": "Empresa Demo", "agent_id": "AGT-08"})[0]
    assert (with_company["client_company"], with_company["agent_id"]) == ("Empresa Demo", "AGT-08")  # what is written can be read back

    edited, error = call(server, "update_incident", {"incident_id": made["id"], "title": "El portal rechaza la contraseña"})
    assert error is None and edited["title"] == "El portal rechaza la contraseña" and edited["description"] == TICKET["description"]

    for status, extra in (("in_progress", {}), ("resolved", {"satisfaction_score": 4})):
        moved, error = call(server, "change_incident_status", {"incident_id": made["id"], "status": status, **extra})
        assert error is None, call.message
        assert moved["status"] == status and moved["allowed_transitions"] == CONTRACT["transitions"][status]

    stored = company["direct"].get(path).json()  # the same record the company API holds
    assert (stored["status"], stored["satisfaction_score"], stored["title"], stored["customer_email"]) == ("resolved", 4, edited["title"], "persona@example.com")
    sent = writes(company, path)
    assert len(sent) == 4 and all(f" PATCH {path} " in line for line in sent[:2]) and all(f" PATCH {path}/status " in line for line in sent[2:])  # status only through the life cycle

    listed, error = call(server, "list_incidents", {"status": ["resolved"], "category": ["ACCESS"], "limit": 5})
    assert error is None and made["id"] in [item["id"] for item in listed["items"]] and listed["total"] >= 1
    mine, error = call(server, "list_incidents", {"client_company": "Empresa Demo", "limit": 20})  # the company API's own filter ("contains")
    assert error is None and mine["total"] == company["direct"].get("/api/incidents", params={"client_company": "Empresa Demo"}).json()["total"] >= 1
    assert all(call(server, "get_incident", {"incident_id": item["id"]})[0]["client_company"] == "Empresa Demo" for item in mine["items"])
    both, error = call(server, "list_incidents", {"status": ["open", "resolved"], "limit": 20})  # any of them, as the company API does
    assert error is None and both["total"] == sum(company["direct"].get("/api/incidents", params={"status": status}).json()["total"] for status in ("open", "resolved"))


def test_what_the_life_cycle_does_not_allow_is_refused_and_nothing_changes(server, company):
    incident_id = create(server)["id"]
    move = lambda **change: call(server, "change_incident_status", {"incident_id": incident_id, **change})[1]  # noqa: E731
    assert move(status="resolved") == errors.CONFLICT and "in_progress" in call.message  # open cannot jump to resolved
    assert move(status="discarded") == errors.INVALID_INPUT and "discard_reason" in call.message
    assert move(status="in_progress", satisfaction_score=5) == errors.INVALID_INPUT
    assert company["direct"].get(f"/api/incidents/{incident_id}").json()["status"] == "open"
    assert move(status="discarded", discard_reason="Duplicado") is None
    assert call(server, "update_incident", {"incident_id": incident_id, "title": "Otro título"})[1] == errors.CONFLICT  # closed tickets are locked


@pytest.mark.parametrize("tool, arguments, code", [
    ("get_incident", {"incident_id": "NXV-999999"}, errors.NOT_FOUND),
    ("change_incident_status", {"incident_id": "NXV-999999", "status": "in_progress"}, errors.NOT_FOUND),
    ("get_incident", {"incident_id": "482"}, errors.INVALID_INPUT),
    ("get_incident", {"incident_id": "NXV-000001/status"}, errors.INVALID_INPUT),
    ("create_incident", {**TICKET, "category": "OTHER"}, errors.INVALID_INPUT),
    ("create_incident", {**TICKET, "origin": "branch"}, errors.INVALID_INPUT),  # a branch ticket needs a real branch
    ("create_incident", {**TICKET, "status": "resolved"}, errors.INVALID_INPUT),  # a ticket cannot be born closed
    ("create_incident", {"title": "sin lo demás"}, errors.INVALID_INPUT),
    ("create_incident", {**TICKET, "description": "d"}, errors.INVALID_INPUT),  # shorter than the contract allows
    ("create_incident", {**TICKET, "agent_id": "AGT-8"}, errors.INVALID_INPUT),
    ("update_incident", {"incident_id": "NXV-000001"}, errors.INVALID_INPUT),
    ("update_incident", {"incident_id": "NXV-000001", "status": "resolved"}, errors.INVALID_INPUT),  # never a generic status change
    ("list_incidents", {"limit": 500}, errors.INVALID_INPUT),
])
def test_wrong_input_is_told_apart_from_other_problems_and_creates_nothing(server, company, tool, arguments, code):
    before = tickets(company)
    assert call(server, tool, arguments) == (None, code)
    assert tickets(company) == before


def test_the_inventory_can_be_looked_up_with_the_same_data_as_the_company_api(server, company):
    def expected(**filters):  # what the company API answers, with the fields the tool gives
        keep = ("id", "name", "sku", "category", "office", "current_stock", "minimum_stock")
        items = [{key: item[key] for key in keep} for item in company["direct"].get("/inventory/products", params=filters).json()]
        return {"items": items, "total": len(items)}

    for filters in ({}, {"office": "Miami"}, {"office": "Valencia"}, {"category": "peripherals"}, {"office": "Miami", "category": "peripherals"}):
        found, error = call(server, "inventory_products", filters)
        assert error is None and found == expected(**filters)
    assert expected()["total"] > expected(office="Miami")["total"] >= 1  # the filters do filter
    one, error = call(server, "inventory_products", {"operation": "read", "product_id": company["product"]["id"]})
    assert error is None and one["total"] == 1 and one["items"][0]["sku"] == "NXV-TEST-001"
    assert call(server, "inventory_products", {"product_id": 9999})[1] == errors.NOT_FOUND


def test_optional_arguments_left_empty_count_as_not_given(server, company):
    """A form sends the fields a person leaves blank as empty text: MCP Playground does."""
    made = create(server, client_company="", agent_id="", customer_email="  ")
    assert made["client_company"] is None and made["agent_id"] is None
    edited, error = call(server, "update_incident", {"incident_id": made["id"], "title": "Con el resto vacío", "description": "", "category": "", "client_company": "", "agent_id": ""})
    assert error is None, call.message
    assert (edited["title"], edited["description"], edited["category"]) == ("Con el resto vacío", TICKET["description"], "ACCESS")
    moved, error = call(server, "change_incident_status", {"incident_id": made["id"], "status": "in_progress", "satisfaction_score": "", "discard_reason": ""})
    assert error is None and moved["status"] == "in_progress", call.message
    listed, error = call(server, "list_incidents", {"status": [], "category": [""], "limit": ""})
    assert error is None and listed["total"] >= 1, call.message
    found, error = call(server, "inventory_products", {"operation": "", "office": "Miami", "category": "", "product_id": ""})
    assert error is None and found["total"] >= 1, call.message
    # a required one left empty is still wrong, and an empty argument that does not exist is still an attempt to write
    assert call(server, "create_incident", {**TICKET, "title": ""})[1] == errors.INVALID_INPUT
    assert call(server, "update_incident", {"incident_id": made["id"], "title": ""})[1] == errors.INVALID_INPUT  # nothing to change
    assert call(server, "inventory_products", {"current_stock": ""})[1] == errors.READ_ONLY


@pytest.mark.parametrize("tool, arguments", [
    ("inventory_products", {"operation": "create"}),
    ("inventory_products", {"operation": "update", "product_id": 1}),
    ("inventory_products", {"operation": "delete", "product_id": 1}),
    ("inventory_products", {"product_id": 1, "current_stock": 99}),
    ("inventory_products", {"name": "Producto nuevo", "sku": "NXV-NEW-001"}),
    ("update_stock", {"product_id": 1, "quantity": 5}),  # tools that do not exist
    ("create_product", {"name": "Producto nuevo"}),
    ("delete_inventory_product", {"product_id": 1}),
    ("register_outbound_order", {"product_id": 1}),
])
def test_every_attempt_to_change_the_inventory_is_refused_out_loud(server, company, tool, arguments):
    before, sent = company["direct"].get("/inventory/products").json(), writes(company, "/inventory")
    assert len(sent) == 1  # the one write is the product this test file created: the log does show writes
    assert call(server, tool, arguments) == (None, errors.READ_ONLY)
    assert "read only" in call.message and "Nothing was modified" in call.message
    assert company["direct"].get("/inventory/products").json() == before and writes(company, "/inventory") == sent


@pytest.mark.parametrize("scopes, tool, arguments", [
    ("incidents:read inventory:read", "create_incident", TICKET),
    ("incidents:read", "change_incident_status", {"incident_id": "NXV-000001", "status": "in_progress"}),
    ("incidents:read", "update_incident", {"incident_id": "NXV-000001", "title": "x"}),
    ("incidents:write", "get_incident", {"incident_id": "NXV-000001"}),
    ("inventory:read", "list_incidents", {}),
    ("incidents:read incidents:write", "inventory_products", {}),
])
def test_a_token_without_the_permission_of_the_tool_cannot_use_it(server, company, scopes, tool, arguments):
    before = tickets(company)
    assert call(server, tool, arguments, scopes=scopes) == (None, errors.MISSING_SCOPES)
    assert f"'{TOOL_SCOPES[tool]}'" in call.message  # it says which permission is missing
    assert tickets(company) == before


@pytest.mark.parametrize("password, address, code", [("wrong-password-123", None, errors.UPSTREAM_AUTH), (PASSWORD, "http://127.0.0.1:1", errors.UPSTREAM_UNAVAILABLE)])
def test_a_company_api_that_refuses_or_does_not_answer_is_said_honestly(company, password, address, code):
    provider, port, app, where = mcp_server(address or company["base"], password)
    with running(app, port):
        assert call(where, "list_incidents") == (None, code)
        assert password not in call.message and "127.0.0.1" not in call.message
    provider.http.shutdown()


def test_the_inventory_client_has_no_way_to_write_and_an_expired_session_signs_in_again():
    assert [name for name in vars(company_api.InventoryApi) if not name.startswith("_")] == ["products", "product"]
    seen = []

    def answer(request: httpx.Request) -> httpx.Response:
        seen.append((request.method, request.url.path, request.headers.get("Authorization")))
        if request.url.path == "/auth/login":
            return httpx.Response(200, json={"access_token": f"session-{sum(path == '/auth/login' for _, path, _ in seen)}"})
        return httpx.Response(401) if request.headers["Authorization"] == "Bearer session-1" else httpx.Response(200, json=[])

    async def ask():
        incidents, inventory = company_api.clients("http://company.test", EMAIL, PASSWORD)
        inventory._session._http = httpx.AsyncClient(base_url="http://company.test", transport=httpx.MockTransport(answer))
        return await inventory.products({}), await inventory.products({})

    assert asyncio.run(ask()) == ([], [])
    assert [(method, path) for method, path, _ in seen] == [("POST", "/auth/login"), ("GET", "/inventory/products"), ("POST", "/auth/login"),
                                                          ("GET", "/inventory/products"), ("GET", "/inventory/products")]


def post(server, scopes: str, tool: str, arguments: dict) -> httpx.Response:
    headers = {"Accept": "application/json, text/event-stream", "Authorization": f"Bearer {token(server, scope=scopes)}"}
    return httpx.post(server["resource"], headers=headers, json={"jsonrpc": "2.0", "id": "abc", "method": "tools/call", "params": {"name": tool, "arguments": arguments}}, timeout=30)


def test_a_missing_permission_is_a_403_of_mcp_auth_unlike_a_missing_token(server):
    response = post(server, "inventory:read", "create_incident", TICKET)
    assert response.status_code == 403 and response.json()["id"] == "abc"
    assert response.json()["error"]["code"] == -32003 and response.json()["error"]["data"] == {"error": "missing_required_scopes", "required_scope": "incidents:write"}
    challenge = response.headers["WWW-Authenticate"]
    assert 'error="missing_required_scopes"' in challenge and 'scope="incidents:write"' in challenge


@pytest.mark.parametrize("scopes, seen", [
    (ALL, TOOLS),
    ("incidents:read", {"get_incident", "list_incidents"}),
    ("incidents:write", {"create_incident", "update_incident", "change_incident_status"}),
    ("inventory:read", {"inventory_products"}),
    ("profile", set()),
])
def test_a_client_is_only_shown_the_tools_its_permissions_allow(server, scopes, seen):
    async def listed():
        async with Client(server["resource"], auth=token(server, scope=scopes)) as client:
            return {tool.name for tool in await client.list_tools()}

    assert asyncio.run(listed()) == seen
    assert set(TOOL_SCOPES) == TOOLS  # no tool without a permission


def test_two_clients_at_once_never_get_each_others_permissions(server):
    async def ask(scopes):
        async with Client(server["resource"], auth=token(server, scope=scopes)) as client:
            try:
                result = await client.call_tool("inventory_products", {"operation": "delete"}, raise_on_error=False)  # never reaches the company API
            except MCPError as refusal:
                return refusal.error.data["error"]
            return json.loads(result.content[0].text)["error"]

    async def together():
        return await asyncio.gather(*(ask("inventory:read" if number % 2 else "incidents:read") for number in range(30)))

    assert asyncio.run(together()) == [errors.READ_ONLY if number % 2 else errors.MISSING_SCOPES for number in range(30)]


def test_every_call_leaves_one_log_line_with_tool_client_and_result_and_nothing_private(server, company, caplog):
    caplog.set_level(logging.INFO)
    secret_title, email = "Titular muy reservado", "persona.privada@example.com"
    made = create(server, title=secret_title, customer_email=email)
    call(server, "get_incident", {"incident_id": made["id"]})
    call(server, "change_incident_status", {"incident_id": made["id"], "status": "resolved"})
    call(server, "create_incident", TICKET | {"category": "persona.privada@example.com"})
    call(server, "inventory_products", {"operation": "delete", "product_id": 1})
    call(server, "update_stock", {"product_id": 1})
    call(server, "borrar todo\nresult=ok", {})
    call(server, "create_incident", TICKET, scopes="incidents:read")
    httpx.post(server["resource"], json={"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "get_incident"}}, timeout=20)

    lines = [record.getMessage() for record in caplog.records if record.name == "nexova.mcp.calls"]
    seen = [dict(part.split("=", 1) for part in line.split()) for line in lines]
    assert [(line["tool"], line["client"], line["result"], line["target"]) for line in seen] == [
        ("create_incident", "nexova-agent", "ok", made["id"]),
        ("get_incident", "nexova-agent", "ok", made["id"]),
        ("change_incident_status", "nexova-agent", "conflict", made["id"]),
        ("create_incident", "nexova-agent", "invalid_input", "-"),
        ("inventory_products", "nexova-agent", "read_only", "1"),
        ("update_stock", "nexova-agent", "read_only", "1"),
        ("borrar_todo_result_ok", "nexova-agent", "unknown_tool", "-"),  # a name cannot forge a line
        ("create_incident", "nexova-agent", "missing_required_scopes", "-"),
        ("get_incident", "-", "missing_auth_header", "-"),
    ]
    everything = "\n".join(record.getMessage() + str(record.exc_info or "") for record in caplog.records)
    for private in (secret_title, email, PASSWORD, "eyJ", TICKET["description"]):
        assert private not in everything, private


@pytest.mark.parametrize("broken", [lambda: RuntimeError("clave=SECRETO en 10.0.0.7"), lambda: KeyError("SECRETO")])
def test_something_unexpected_is_an_internal_error_without_details(server, monkeypatch, caplog, broken):
    async def fail(self, incident_id):
        raise broken()

    monkeypatch.setattr(company_api.IncidentsApi, "get", fail)
    caplog.set_level(logging.INFO)
    assert call(server, "get_incident", {"incident_id": "NXV-000001"}) == (None, errors.INTERNAL)
    assert "SECRETO" not in call.message and "SECRETO" not in caplog.text


def test_data_of_the_company_api_that_does_not_fit_is_not_repeated_to_anyone(server, monkeypatch, caplog):
    async def strange(self, incident_id):
        return {"id": incident_id, "status": "SECRETO"}

    monkeypatch.setattr(company_api.IncidentsApi, "get", strange)
    caplog.set_level(logging.INFO)
    assert call(server, "get_incident", {"incident_id": "NXV-000001"}) == (None, errors.INTERNAL)
    assert "SECRETO" not in call.message and "SECRETO" not in caplog.text


def test_the_tools_check_the_permission_again_on_their_own():
    from types import SimpleNamespace

    from company_tools_mcp import tools

    for info in (None, SimpleNamespace(scopes=["incidents:read"])):
        with pytest.raises(errors.CompanyToolError, match="missing_required_scopes"):
            tools._require(SimpleNamespace(auth_info=info), "incidents:write")

