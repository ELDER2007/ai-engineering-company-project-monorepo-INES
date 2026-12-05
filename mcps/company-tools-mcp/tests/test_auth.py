"""OAuth of the server, against a made-up authorization server on this machine: its own throw-away keys, no account anywhere."""

from __future__ import annotations

import asyncio

import httpx
import pytest
from fastmcp import Client, FastMCP

from company_tools_mcp import get_token
from company_tools_mcp import settings as configuration
from company_tools_mcp.server import SCOPES, authorization_server, build_app, build_auth
from helpers import CLIENT_ID, CLIENT_SECRET, OTHER_KEY, KEY, Provider, free_port, running, token

API_ACCOUNT = {"NEXOVA_API_EMAIL": "mcp-server@example.com", "NEXOVA_API_PASSWORD": "not-used-here-123"}


@pytest.fixture(scope="module")
def server():
    """The real application on a real port, with one probe tool that says who the server believes is calling."""
    provider, port = Provider(), free_port()
    resource = f"http://127.0.0.1:{port}/mcp"
    settings = configuration.load({"MCP_AUTH_ISSUER": provider.issuer, "MCP_RESOURCE_URL": resource, "MCP_PORT": str(port), **API_ACCOUNT})
    description = authorization_server(settings)
    auth = build_auth(settings, description)
    mcp = FastMCP("probe")

    @mcp.tool
    def who_am_i() -> dict:
        info = auth.auth_info
        return {"client": info.client_id if info else None, "scopes": info.scopes if info else None}

    with running(build_app(settings, description, mcp=mcp, auth=auth), port):
        yield {"issuer": provider.issuer, "resource": resource, "base": f"http://127.0.0.1:{port}", "provider": provider}
    provider.http.shutdown()


def post(server, bearer: str | None):
    headers = {"Accept": "application/json, text/event-stream", "Content-Type": "application/json"}
    if bearer is not None:
        headers["Authorization"] = bearer
    return httpx.post(server["resource"], headers=headers, json={"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}, timeout=20)


def test_the_protected_resource_metadata_is_public_and_says_where_to_get_a_token(server):
    response = httpx.get(f"{server['base']}/.well-known/oauth-protected-resource/mcp", timeout=20)
    assert response.status_code == 200
    metadata = response.json()
    assert metadata["resource"] == server["resource"] and metadata["authorization_servers"] == [server["issuer"]] and metadata["scopes_supported"] == SCOPES


def refused(response, code: str):
    """401 with the code of MCP Auth, told in a JSON-RPC error (what an MCP client shows) and in the header (what an OAuth client reads)."""
    assert response.status_code == 401 and "who_am_i" not in response.text
    error = response.json()["error"]
    assert error["code"] == -32001 and error["data"] == {"error": code} and error["message"].startswith(f"{code}: ")
    assert f'error="{code}"' in response.headers["WWW-Authenticate"] and "oauth-protected-resource/mcp" in response.headers["WWW-Authenticate"]


@pytest.mark.parametrize("bearer, code", [(None, "missing_auth_header"), ("", "missing_auth_header"), ("Bearer", "invalid_auth_header_format"),
                                          ("Basic dXNlcjpwYXNz", "invalid_auth_header_format"), ("Bearer not-a-token", "invalid_token")])
def test_without_a_token_nothing_can_be_listed_and_it_says_where_to_get_one(server, bearer, code):
    refused(post(server, bearer), code)


@pytest.mark.parametrize("claims, code", [({"exp": 1_000_000}, "invalid_token"), ({"aud": "https://another.example/mcp"}, "invalid_audience"),
                                          ({"iss": "https://another-issuer.example"}, "invalid_issuer"), ({"key": OTHER_KEY}, "invalid_token")])
def test_an_expired_foreign_or_forged_token_is_refused(server, claims, code):
    claims = dict(claims)
    key = claims.pop("key", KEY)
    refused(post(server, f"Bearer {token(server, key=key, **claims)}"), code)


def test_a_request_too_large_to_read_is_refused(server):
    response = httpx.post(server["resource"], content=b"x" * 1_100_000, timeout=20)
    assert response.status_code == 413 and response.json()["error"] == "request_too_large"


def test_with_a_valid_token_the_tools_are_listed_and_the_caller_is_known_inside_them(server):
    async def ask():
        async with Client(server["resource"], auth=token(server)) as client:
            names = [tool.name for tool in await client.list_tools()]
            return names, (await client.call_tool("who_am_i", {})).data

    names, who = asyncio.run(ask())
    assert names == ["who_am_i"] and who == {"client": "nexova-agent", "scopes": ["incidents:read", "inventory:read"]}


@pytest.mark.parametrize("environment, message", [
    ({}, "MCP_AUTH_ISSUER and MCP_RESOURCE_URL not set"),
    ({"MCP_AUTH_ISSUER": "https://id.example"}, "MCP_RESOURCE_URL not set"),
    ({"MCP_AUTH_ISSUER": "http://id.example", "MCP_RESOURCE_URL": "https://mcp.example/mcp"}, "https"),
    ({"MCP_AUTH_ISSUER": "https://id.example", "MCP_RESOURCE_URL": "https://mcp.example/mcp", "MCP_AUTH_ISSUER_TYPE": "none"}, "oidc or oauth"),
])
def test_without_oauth_settings_the_server_does_not_start(environment, message):
    with pytest.raises(configuration.SettingsError, match=message):
        configuration.load(environment)


def test_without_an_account_in_the_company_api_the_server_does_not_start_and_the_password_is_never_shown():
    oauth = {"MCP_AUTH_ISSUER": "https://id.example", "MCP_RESOURCE_URL": "https://mcp.example/mcp"}
    with pytest.raises(configuration.SettingsError, match="NEXOVA_API_EMAIL and NEXOVA_API_PASSWORD not set"):
        configuration.load(oauth)
    assert API_ACCOUNT["NEXOVA_API_PASSWORD"] not in repr(configuration.load(oauth | API_ACCOUNT))


def test_a_token_asked_with_the_command_is_accepted_by_the_server(server, monkeypatch, capsys):
    for name, value in (("MCP_AUTH_ISSUER", server["issuer"]), ("MCP_RESOURCE_URL", server["resource"]), ("MCP_CLIENT_ID", CLIENT_ID), ("MCP_CLIENT_SECRET", CLIENT_SECRET)):
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("MCP_AUTH_ISSUER_TYPE", raising=False)
    assert get_token.main(["inventory:read"]) == 0
    out = capsys.readouterr()
    assert "inventory:read" in out.err and CLIENT_SECRET not in out.out + out.err

    async def who():
        async with Client(server["resource"], auth=out.out.strip()) as client:
            return (await client.call_tool("who_am_i", {})).data

    assert asyncio.run(who()) == {"client": CLIENT_ID, "scopes": ["inventory:read"]}

    monkeypatch.setenv("MCP_CLIENT_SECRET", "wrong-secret")
    assert get_token.main([]) == 1
    out = capsys.readouterr()
    assert out.out == "" and "invalid_client" in out.err and "wrong-secret" not in out.err
    monkeypatch.delenv("MCP_CLIENT_ID")
    assert get_token.main([]) == 1 and "MCP_CLIENT_ID not set" in capsys.readouterr().err


def test_a_provider_that_refuses_the_resource_parameter_is_asked_with_the_audience_alone(server, monkeypatch, capsys):
    for name, value in (("MCP_AUTH_ISSUER", server["issuer"]), ("MCP_RESOURCE_URL", server["resource"]), ("MCP_CLIENT_ID", CLIENT_ID), ("MCP_CLIENT_SECRET", CLIENT_SECRET)):
        monkeypatch.setenv(name, value)
    monkeypatch.delenv("MCP_AUTH_ISSUER_TYPE", raising=False)
    monkeypatch.setattr(server["provider"], "refuses_resource", True)
    assert get_token.main(["inventory:read"]) == 0
    assert post(server, f"Bearer {capsys.readouterr().out.strip()}").status_code == 200


def test_a_request_forwarded_with_a_public_address_is_served(server):
    """Behind the port forwarding of Codespaces the Host is not 127.0.0.1, and MCP Playground may send its own Origin: only the token decides."""
    headers = {"Accept": "application/json, text/event-stream", "Host": "name-8900.app.github.dev", "Origin": "https://www.mcpplayground.tech"}
    listing = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
    assert httpx.post(server["resource"], headers=headers, json=listing, timeout=20).status_code == 401
    answer = httpx.post(server["resource"], headers=headers | {"Authorization": f"Bearer {token(server)}"}, json=listing, timeout=20)
    assert answer.status_code == 200 and "who_am_i" in answer.text

