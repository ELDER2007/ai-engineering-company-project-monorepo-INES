"""Start the server: ``uv run python -m company_tools_mcp`` from ``mcps/company-tools-mcp`` (settings: see README.md)."""

from __future__ import annotations

import logging
import sys

import uvicorn

from . import settings as configuration
from .server import authorization_server, build_app


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)
    try:
        settings = configuration.load()
        provider = authorization_server(settings)
    except configuration.SettingsError as problem:
        print(f"ERROR: {problem}", file=sys.stderr)
        return 1
    except Exception as problem:  # noqa: BLE001 - the provider cannot be reached or is not a valid one
        print(f"ERROR: the authorization server cannot be read ({type(problem).__name__}): check MCP_AUTH_ISSUER", file=sys.stderr)
        return 1
    uvicorn.run(build_app(settings, provider), host=settings.host, port=settings.port)
    return 0


if __name__ == "__main__":
    sys.exit(main())
