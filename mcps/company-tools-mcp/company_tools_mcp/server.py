"""The MCP server and its OAuth, wired with MCP Auth (not with the auth helpers of FastMCP).

* Protected Resource Metadata (RFC 9728) at ``/.well-known/oauth-protected-resource...``: public, it tells a client where to get a token.
* Every request to ``/mcp`` needs a bearer JWT of that provider, for this resource: no listing and no calling without it.
* Each tool needs its own permission (``access.py``).
* ``mcp_auth.auth_info`` says, inside a tool, who is calling and with which scopes.

The server is a resource server only: it never issues tokens.
"""

from __future__ import annotations

import logging

from fastmcp import FastMCP
from mcpauth import MCPAuth
from mcpauth.config import AuthServerConfig, AuthServerType
from mcpauth.types import ResourceServerConfig, ResourceServerMetadata
from mcpauth.utils import fetch_server_config
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.routing import Mount

from . import access, api, tools
from .settings import Settings

# Least privilege: one permission for each kind of access. Reading the inventory is the only thing that can be granted about it.
SCOPES = [access.READ, access.WRITE, access.STOCK]
INSTRUCTIONS = "Tools of Nexova: manage the tickets of the Incidents Manager and look up (never change) the inventory."


def authorization_server(settings: Settings) -> AuthServerConfig:
    """The provider's own description, read from its discovery address."""
    return fetch_server_config(settings.issuer, type=AuthServerType.OIDC if settings.issuer_type == "oidc" else AuthServerType.OAUTH)


def build_auth(settings: Settings, provider: AuthServerConfig) -> MCPAuth:
    metadata = ResourceServerMetadata(resource=settings.resource, authorization_servers=[provider], scopes_supported=SCOPES, resource_name="Nexova company tools")
    return MCPAuth(protected_resources=ResourceServerConfig(metadata=metadata))


def build_app(settings: Settings, provider: AuthServerConfig, mcp: FastMCP | None = None, auth: MCPAuth | None = None) -> Starlette:
    """The ASGI application: the public metadata, and everything else behind the bearer token. Without ``mcp``, the server with the company tools."""
    auth = auth or build_auth(settings, provider)
    # FastMCP logs the values of a failed call (they may be personal data). audit.py is the record of what happened
    logging.getLogger("fastmcp").setLevel(logging.CRITICAL)
    if mcp is None:
        mcp = FastMCP("nexova-company-tools", instructions=INSTRUCTIONS, mask_error_details=True)
        tools.register(mcp, auth, *api.clients(settings.api_url, settings.api_email, settings.api_password))
    mcp_app = mcp.http_app(path="/mcp", stateless_http=True)  # each request carries its token: no session to hijack, and the caller is known in the tool
    return Starlette(
        routes=[*auth.resource_metadata_router().routes, Mount("/", app=mcp_app, middleware=[Middleware(access.RequireToolScope, auth=auth, resource=settings.resource)])],
        lifespan=mcp_app.lifespan,
    )
