"""What the ticket tool needs to be tried for real: the company API and the company tools MCP server, each in its own process with throw-away data, and a
made-up OAuth provider (``mcps/company-tools-mcp/tests/helpers.py``). The agent reaches the tickets only through them.

The MCP server has its own Python: NEXOVA_MCP_PYTHON if set, otherwise ``uv run --project mcps/company-tools-mcp``.
"""

from __future__ import annotations

import contextlib
import os
import secrets
import shutil
import subprocess
import sys
import time
from pathlib import Path

import httpx

REPO = Path(__file__).resolve().parents[2]
sys.path.append(str(REPO / "mcps" / "company-tools-mcp" / "tests"))

from helpers import CLIENT_ID, CLIENT_SECRET, Provider, free_port  # noqa: E402

EMAIL = "mcp-server@example.com"


def _start(command: list[str], cwd: Path, environment: dict, log: Path, url: str) -> subprocess.Popen:
    process = subprocess.Popen(command, cwd=cwd, env=environment, stdout=log.open("w"), stderr=subprocess.STDOUT)
    deadline = time.monotonic() + 120
    while True:
        assert process.poll() is None and time.monotonic() < deadline, log.read_text()[-3000:]
        try:
            httpx.get(url, timeout=2)
            return process
        except httpx.HTTPError:
            time.sleep(0.2)


@contextlib.contextmanager
def running_stack(folder: Path, data: Path | None = None, account: tuple[str, str] | None = None):
    """``data`` and ``account`` (email, password) to use data that already has its users; by default, new throw-away data.

    Yields the settings of the agent (``environment``), an authenticated client of the API (``direct``), the data folder and the two logs."""
    data = data or folder / "data"
    email, password = account or (EMAIL, secrets.token_urlsafe(18))
    base = {name: os.environ[name] for name in ("PATH", "HOME") if name in os.environ} | {"PYTHONDONTWRITEBYTECODE": "1"}
    provider, api_port, mcp_port = Provider(), free_port(), free_port()
    api, resource = f"http://127.0.0.1:{api_port}", f"http://127.0.0.1:{mcp_port}/mcp"
    # every variable the .env of the API could give is set here first: nothing real is ever reached
    api_environment = base | dict.fromkeys(("DATABASE_URL", "TELEMETRY_DATABASE_URL", "REPORTING_DATABASE_URL", "LLM_BASE_URL", "LLM_API_KEY", "EMBEDDING_MODEL_ID", "GENERATION_MODEL_ID"), "")
    api_environment |= {"DATA_DIR": str(data), "SECRET_KEY": secrets.token_hex(32), "ACCESS_TOKEN_EXPIRE_MINUTES": "30", "AUTH_INITIAL_EMAIL": email,
                        "AUTH_INITIAL_PASSWORD": password, "PIPELINE_ENV_FILE": "/nonexistent/.env"}
    mcp_environment = base | {"MCP_AUTH_ISSUER": provider.issuer, "MCP_RESOURCE_URL": resource, "MCP_PORT": str(mcp_port), "NEXOVA_API_URL": api,
                              "NEXOVA_API_EMAIL": email, "NEXOVA_API_PASSWORD": password}
    mcp_python = os.environ.get("NEXOVA_MCP_PYTHON")
    mcp_command = [mcp_python] if mcp_python else [shutil.which("uv") or str(Path.home() / ".local/bin/uv"), "run", "--project", str(REPO / "mcps/company-tools-mcp"), "python"]
    processes: list[subprocess.Popen] = []
    try:
        api_log, mcp_log = folder / "api.log", folder / "mcp.log"
        processes.append(_start([sys.executable, "-m", "uvicorn", "main:app", "--host", "127.0.0.1", "--port", str(api_port)], REPO / "services/api", api_environment, api_log, f"{api}/docs"))
        processes.append(_start([*mcp_command, "-m", "company_tools_mcp"], REPO / "mcps/company-tools-mcp", mcp_environment, mcp_log, resource))
        direct = httpx.Client(base_url=api, timeout=20)
        signed = direct.post("/auth/login", data={"username": email, "password": password})
        direct.headers["Authorization"] = f"Bearer {signed.json()['access_token']}"
        yield {"environment": {"MCP_SERVER_URL": resource, "MCP_AUTH_ISSUER": provider.issuer, "MCP_CLIENT_ID": CLIENT_ID, "MCP_CLIENT_SECRET": CLIENT_SECRET,
                               "MCP_RESOURCE_URL": resource},
               "direct": direct, "data": data, "api_log": api_log, "mcp_log": mcp_log, "provider": provider}
    finally:
        for process in processes:
            process.terminate()
        for process in processes:
            process.wait(timeout=20)
        provider.http.shutdown()
