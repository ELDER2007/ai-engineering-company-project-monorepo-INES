"""What the server needs, from the environment. Without an authorization server it does not start: it is never left open."""

from __future__ import annotations

import os
from dataclasses import dataclass
from urllib.parse import urlparse


class SettingsError(RuntimeError):
    pass


@dataclass(frozen=True)
class Settings:
    issuer: str  # MCP_AUTH_ISSUER: the OAuth 2.1 / OIDC provider that issues the access tokens
    issuer_type: str  # MCP_AUTH_ISSUER_TYPE: "oidc" (default) or "oauth"
    resource: str  # MCP_RESOURCE_URL: the public address of this server's MCP endpoint, which is also the audience of the tokens
    host: str
    port: int
    api_url: str  # NEXOVA_API_URL: the company API (services/api) the tools use
    api_email: str  # NEXOVA_API_EMAIL / NEXOVA_API_PASSWORD: the account of THIS server in that API (not an administrator)
    api_password: str

    def __repr__(self) -> str:  # never show the password, not even by accident
        return f"Settings(issuer={self.issuer!r}, resource={self.resource!r}, api_url={self.api_url!r})"


def _url(value: str, name: str) -> str:
    parsed = urlparse(value)
    local = parsed.hostname in ("localhost", "127.0.0.1")
    if parsed.scheme not in ("https", "http") or not parsed.hostname or (parsed.scheme == "http" and not local):
        raise SettingsError(f"{name} has to be an https address (http only on this machine)")
    return value


def load(environ: dict | None = None) -> Settings:
    env = os.environ if environ is None else environ
    issuer, resource = env.get("MCP_AUTH_ISSUER", "").strip(), env.get("MCP_RESOURCE_URL", "").strip()
    missing = [name for name, value in (("MCP_AUTH_ISSUER", issuer), ("MCP_RESOURCE_URL", resource)) if not value]
    if missing:
        raise SettingsError(f"{' and '.join(missing)} not set: the server does not start without OAuth (see README.md)")
    kind = env.get("MCP_AUTH_ISSUER_TYPE", "oidc").strip().lower()
    if kind not in ("oidc", "oauth"):
        raise SettingsError("MCP_AUTH_ISSUER_TYPE has to be oidc or oauth")
    try:
        port = int(env.get("MCP_PORT", "8900"))
    except ValueError:
        raise SettingsError("MCP_PORT has to be a number") from None
    issuer, resource = _url(issuer, "MCP_AUTH_ISSUER"), _url(resource, "MCP_RESOURCE_URL")
    api_url, email, password = env.get("NEXOVA_API_URL", "http://127.0.0.1:8000").strip(), env.get("NEXOVA_API_EMAIL", "").strip(), env.get("NEXOVA_API_PASSWORD", "")
    if not email or not password:
        raise SettingsError("NEXOVA_API_EMAIL and NEXOVA_API_PASSWORD not set: the account of this server in the company API (see README.md)")
    return Settings(issuer, kind, resource, env.get("MCP_HOST", "127.0.0.1"), port, _url(api_url, "NEXOVA_API_URL"), email, password)
