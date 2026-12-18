"""The agent as a client of the company tools MCP server (``mcps/company-tools-mcp``): its settings, its token and one session.

Settings (environment): MCP_SERVER_URL (where the server answers, ending in /mcp), MCP_AUTH_ISSUER (the OAuth provider; MCP_AUTH_ISSUER_TYPE ``oidc`` or
``oauth``), MCP_CLIENT_ID and MCP_CLIENT_SECRET (the application of the agent there) and MCP_RESOURCE_URL (the audience of the token: the public address of the
server; by default MCP_SERVER_URL). The token is asked with the client credentials of the agent, for ``incidents:read`` only, and kept in memory until it expires.
Nothing here is written to a log or a trace: no token, no secret, no address.
"""

from __future__ import annotations

import json
import logging
import os
import threading
import time
from contextlib import asynccontextmanager
from urllib.parse import urlsplit

import httpx
from langchain_core.tools import ToolException
from langchain_mcp_adapters.sessions import create_session
from langchain_mcp_adapters.tools import load_mcp_tools

logger = logging.getLogger(__name__)
SCOPES = "incidents:read"  # the agent only reads tickets: it asks for nothing else
_tokens: dict[tuple, tuple[str, float]] = {}
_lock = threading.Lock()


class NotConfigured(RuntimeError):
    pass


class ToolRefused(RuntimeError):
    """The server answered that it cannot do it. ``code`` is one of the codes it documents."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _address(name: str, value: str) -> str:
    parts = urlsplit(value)
    if parts.scheme != "https" and not (parts.scheme == "http" and parts.hostname in ("localhost", "127.0.0.1", "::1")):
        raise NotConfigured(f"{name} must be an https address (http only on this machine)")
    return value.rstrip("/")


def settings() -> dict:
    read = {name: os.environ.get(name, "").strip() for name in ("MCP_SERVER_URL", "MCP_AUTH_ISSUER", "MCP_CLIENT_ID", "MCP_CLIENT_SECRET")}
    missing = [name for name, value in read.items() if not value]
    if missing:
        raise NotConfigured(f"{', '.join(missing)} not set")
    url = _address("MCP_SERVER_URL", read["MCP_SERVER_URL"])
    return {"url": url, "issuer": _address("MCP_AUTH_ISSUER", read["MCP_AUTH_ISSUER"]), "client_id": read["MCP_CLIENT_ID"], "secret": read["MCP_CLIENT_SECRET"],
            "resource": os.environ.get("MCP_RESOURCE_URL", "").strip() or url, "oauth": os.environ.get("MCP_AUTH_ISSUER_TYPE", "").strip().lower() == "oauth"}


def _discovery(issuer: str, oauth: bool) -> str:
    if not oauth:
        return f"{issuer}/.well-known/openid-configuration"
    parts = urlsplit(issuer)  # RFC 8414: the well-known part goes between the host and the path of the issuer
    return f"{parts.scheme}://{parts.netloc}/.well-known/oauth-authorization-server{parts.path}"


async def _token(config: dict, timeout: float) -> str:
    key = (config["issuer"], config["client_id"], config["resource"])
    with _lock:
        kept = _tokens.get(key)
    if kept and kept[1] > time.monotonic():
        return kept[0]
    async with httpx.AsyncClient(timeout=timeout) as http:
        described = await http.get(_discovery(config["issuer"], config["oauth"]))
        described.raise_for_status()
        endpoint = _address("token_endpoint", described.json()["token_endpoint"])
        # "resource" (RFC 8707) is what providers such as Logto read; "audience" is Auth0's name for it. Auth0 refuses a request
        # that carries "resource", so a request refused as invalid is asked again with "audience" alone.
        form = {"grant_type": "client_credentials", "scope": SCOPES, "audience": config["resource"]}
        client = (config["client_id"], config["secret"])
        answer = await http.post(endpoint, data={**form, "resource": config["resource"]}, auth=client)
        if answer.status_code == 400 and "invalid_request" in answer.text:
            answer = await http.post(endpoint, data=form, auth=client)
        answer.raise_for_status()
        body = answer.json()
    with _lock:
        _tokens[key] = (body["access_token"], time.monotonic() + max(0, float(body.get("expires_in", 60)) - 30))
    return body["access_token"]


def forget_tokens() -> None:
    with _lock:
        _tokens.clear()


@asynccontextmanager
async def company_tools(timeout: float):
    """One session with the server: ``call(tool_name, arguments)`` runs a tool it offers to this agent and gives its structured result."""
    config = settings()
    token = await _token(config, timeout)
    connection = {"transport": "streamable_http", "url": config["url"], "headers": {"Authorization": f"Bearer {token}"}, "timeout": timeout, "sse_read_timeout": timeout}
    async with create_session(connection) as session:
        await session.initialize()
        offered = {tool.name: tool for tool in await load_mcp_tools(session, handle_tool_errors=False)}

        async def call(name: str, arguments: dict) -> dict:
            try:
                message = await offered[name].ainvoke({"type": "tool_call", "id": name, "name": name, "args": arguments})
            except ToolException as refusal:
                text = str(refusal)
                try:
                    code = json.loads(text[text.index("{"): text.rindex("}") + 1])["error"]
                except (ValueError, KeyError, TypeError):
                    code = "unknown"
                raise ToolRefused(code) from None
            return message.artifact["structured_content"]

        yield call


def reason(problem: BaseException) -> str:
    """Why it failed, safe to log: the kind of problem and the HTTP status, never a message that could carry an address or a token."""
    while isinstance(problem, BaseExceptionGroup) and problem.exceptions:
        problem = problem.exceptions[0]
    if isinstance(problem, (NotConfigured, ToolRefused)):
        return f"{type(problem).__name__}: {problem}"
    if isinstance(problem, httpx.HTTPStatusError):
        if problem.response.status_code == 401:
            forget_tokens()  # the next question asks for a new one
        return f"HTTP {problem.response.status_code}"
    return type(problem).__name__
