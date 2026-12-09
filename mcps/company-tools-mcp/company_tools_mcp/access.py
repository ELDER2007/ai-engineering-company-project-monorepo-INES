"""Who may do what (least privilege), with MCP Auth.

MCP Auth checks ``required_scopes`` per HTTP request, and every tool arrives at the same endpoint. So the request is read first and handed to the
bearer check of MCP Auth that requires the permission of the tool it calls. Without a valid token: 401. With a valid token lacking the permission: 403.
Both keep MCP Auth's code and ``WWW-Authenticate`` header; the body is a JSON-RPC error, so an MCP client shows the real reason and not a generic one.
The tools check the permission again on their own, and ``tools/list`` only shows what the token may use.
"""

from __future__ import annotations

import json

import jwt
from fastmcp.server.middleware import Middleware
from mcpauth import MCPAuth
from starlette.responses import JSONResponse

from . import audit

READ, WRITE, STOCK = "incidents:read", "incidents:write", "inventory:read"
TOOL_SCOPES = {  # one permission per tool, the smallest that does its task
    "get_incident": READ,
    "list_incidents": READ,
    "create_incident": WRITE,
    "update_incident": WRITE,
    "change_incident_status": WRITE,
    "inventory_products": STOCK,
}
MAX_BODY_BYTES = 1_000_000
UNAUTHENTICATED, UNAUTHORIZED = -32001, -32003  # JSON-RPC error codes of a 401 and of a 403


def _read(body: bytes) -> tuple[str | None, str | int | None]:
    """The tool the request calls, if it calls one, and the id of the request."""
    try:
        message = json.loads(body)
        request_id = message.get("id")
        name = message["params"]["name"] if message.get("method") == "tools/call" else None
    except (ValueError, RecursionError, KeyError, TypeError, AttributeError):
        return None, None
    return (name if isinstance(name, str) else None), (request_id if isinstance(request_id, (str, int)) else None)


class RequireToolScope:
    """ASGI layer in front of the MCP endpoint."""

    def __init__(self, app, auth: MCPAuth, resource: str):
        def check(required_scopes: list[str] | None = None):
            return auth.bearer_auth_middleware("jwt", resource=resource, audience=resource, required_scopes=required_scopes)(app)

        self.app = app
        self._any_valid_token = check()
        self._with_scope = {scope: check([scope]) for scope in sorted(set(TOOL_SCOPES.values()))}

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        body, pending = b"", []
        while True:
            message = await receive()
            pending.append(message)
            body += message.get("body", b"")
            if len(body) > MAX_BODY_BYTES:
                refusal = JSONResponse({"error": "request_too_large", "error_description": "The request is too large."}, status_code=413)
                return await refusal(scope, receive, send)
            if not message.get("more_body"):
                break

        async def replay():
            return pending.pop(0) if pending else await receive()

        held: list[dict] = []  # a refusal is kept back to explain it

        async def watch(message):
            if held or (message["type"] == "http.response.start" and message["status"] in (401, 403)):
                held.append(message)
            else:
                await send(message)

        tool, request_id = _read(body)
        needed = TOOL_SCOPES.get(tool)
        await self._with_scope.get(needed, self._any_valid_token)(scope, replay, watch)
        if held:
            await self._refuse(scope, send, held, tool, needed, request_id)

    async def _refuse(self, scope, send, held: list[dict], tool: str | None, needed: str | None, request_id: str | int | None):
        start, content = held[0], b"".join(message.get("body", b"") for message in held[1:])
        try:
            refusal = json.loads(content)
            code, description = refusal["error"], refusal.get("error_description", "")
        except (ValueError, KeyError, TypeError):  # not a refusal of MCP Auth: leave it as it is
            for message in held:
                await send(message)
            return
        claims: dict = {}
        headers = {name.decode(): value.decode() for name, value in start["headers"] if name.lower() not in (b"content-length", b"content-type")}
        data = {"error": code}
        if start["status"] == 403:
            # MCP Auth answers 403 only after the signature, issuer and audience passed: these claims are genuine
            claims = jwt.decode(dict(scope["headers"])[b"authorization"].split()[-1], options={"verify_signature": False})
            description = f"this tool needs the permission '{needed}', which the token does not carry"
            data["required_scope"] = needed
            challenge = next((name for name in headers if name.lower() == "www-authenticate"), None)
            if challenge:
                headers[challenge] += f', scope="{needed}"'
        audit.record(tool=tool, client=claims.get("client_id") or claims.get("azp"), subject=claims.get("sub"), result=code)
        if request_id is not None:
            number = UNAUTHORIZED if start["status"] == 403 else UNAUTHENTICATED
            refusal = {"jsonrpc": "2.0", "id": request_id, "error": {"code": number, "message": f"{code}: {description}", "data": data}}
        await JSONResponse(refusal, status_code=start["status"], headers=headers)(scope, _nothing, send)


async def _nothing():
    return {"type": "http.disconnect"}


class ShowOnlyAllowedTools(Middleware):
    def __init__(self, auth: MCPAuth):
        self._auth = auth

    async def on_list_tools(self, context, call_next):
        info = self._auth.auth_info
        return [tool for tool in await call_next(context) if info is not None and TOOL_SCOPES.get(tool.name) in info.scopes]
