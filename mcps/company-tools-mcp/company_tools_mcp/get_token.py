"""Ask the authorization server for an access token for this server (OAuth client credentials), to use it from MCP Playground or another client.

``uv run python -m company_tools_mcp.get_token [scope ...]``  (all three permissions if none is named)

Reads MCP_AUTH_ISSUER, MCP_AUTH_ISSUER_TYPE, MCP_RESOURCE_URL and MCP_CLIENT_ID; the secret is MCP_CLIENT_SECRET or is typed without being shown.
Only the token goes to the standard output. Nothing is saved.
"""

from __future__ import annotations

import getpass
import os
import sys

import httpx
from mcpauth.config import AuthServerType
from mcpauth.utils import fetch_server_config

from .access import READ, STOCK, WRITE


class TokenError(RuntimeError):
    """The provider did not give a token."""


def request_token(token_endpoint: str, client_id: str, client_secret: str, resource: str, scopes: list[str]) -> dict:
    # "resource" (RFC 8707) is what providers such as Logto read; "audience" is Auth0's name for it. Auth0 refuses a request
    # that carries "resource", so a request refused as invalid is asked again with "audience" alone.
    form = {"grant_type": "client_credentials", "scope": " ".join(scopes), "audience": resource}
    try:
        for sent in ({**form, "resource": resource}, form):
            response = httpx.post(token_endpoint, data=sent, auth=(client_id, client_secret), timeout=15)
            answer = response.json()
            if (response.status_code, answer.get("error")) != (400, "invalid_request"):
                break
    except (httpx.HTTPError, ValueError) as problem:
        raise TokenError(f"the token endpoint did not answer properly ({type(problem).__name__})") from None
    if response.status_code != 200 or "access_token" not in answer:
        raise TokenError(f"{response.status_code} {answer.get('error', '')}: {answer.get('error_description', 'no access token')}")
    return answer


def main(scopes: list[str]) -> int:
    names = ("MCP_AUTH_ISSUER", "MCP_RESOURCE_URL", "MCP_CLIENT_ID")
    missing = [name for name in names if not os.environ.get(name, "").strip()]
    if missing:
        print(f"ERROR: {', '.join(missing)} not set (see README.md)", file=sys.stderr)
        return 1
    issuer, resource, client_id = (os.environ[name].strip() for name in names)
    secret = os.environ.get("MCP_CLIENT_SECRET") or getpass.getpass("Client secret (it is not shown): ", stream=sys.stderr)
    kind = AuthServerType.OAUTH if os.environ.get("MCP_AUTH_ISSUER_TYPE", "").strip().lower() == "oauth" else AuthServerType.OIDC
    try:
        endpoint = fetch_server_config(issuer, type=kind).metadata.token_endpoint
        answer = request_token(endpoint, client_id, secret, resource, scopes or [READ, WRITE, STOCK])
    except TokenError as problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    except Exception as problem:  # noqa: BLE001 - the provider cannot be read
        print(f"ERROR: the authorization server cannot be read ({type(problem).__name__}): check MCP_AUTH_ISSUER", file=sys.stderr)
        return 1
    print(f"permissions granted: {answer.get('scope', '(not said)')} | valid for {answer.get('expires_in', '?')} s", file=sys.stderr)
    print(answer["access_token"])
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
