"""Which client company each signed-in user belongs to. The ONLY source of "who is this customer": it never comes from what the person writes.

The users of the platform have no company field (and their stored shape is a contract of its own), so the link lives here: a small SQLite file next to the
memory (``AGENT_ACCOUNTS_DB``, or ``accounts.sqlite`` beside the memory database). Somebody with access to the server assigns it::

    uv run python -m support_agent --assign-client "Logify GmbH" --user <user id>

A user without a company gets ``""``, and the agent then answers nothing about tickets or documents of any company (``texts.NO_ACCOUNT``): it fails closed.
"""

from __future__ import annotations

import os
import sqlite3
from contextlib import closing
from datetime import datetime, timezone
from pathlib import Path

from ..memory import store

_SCHEMA = "CREATE TABLE IF NOT EXISTS accounts (user_id TEXT PRIMARY KEY, client_company TEXT NOT NULL, assigned_at TEXT NOT NULL)"


def database() -> Path:
    if os.environ.get("AGENT_ACCOUNTS_DB"):
        return Path(os.environ["AGENT_ACCOUNTS_DB"])
    return store.database().with_name("accounts.sqlite")


def _connect() -> sqlite3.Connection:
    path = database()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
    connection = sqlite3.connect(path, timeout=5)
    connection.execute(_SCHEMA)
    return connection


def assign(user: str, client_company: str) -> None:
    """Link ``user`` to ``client_company`` (replacing any earlier link)."""
    user, client_company = user.strip(), " ".join(client_company.split())
    if not user or not 1 <= len(client_company) <= 120:
        raise ValueError("a user id and a client company of 1 to 120 characters are needed")
    with closing(_connect()) as connection, connection:
        connection.execute("INSERT OR REPLACE INTO accounts VALUES (?, ?, ?)", (user, client_company, datetime.now(timezone.utc).isoformat()))


def client_of(user: str) -> str:
    """The client company of ``user``, or ``""`` when none is assigned."""
    with closing(_connect()) as connection:
        row = connection.execute("SELECT client_company FROM accounts WHERE user_id = ?", (user,)).fetchone()
    return row[0] if row else ""


def known_clients() -> list[str]:
    """Every client company that has a user: the names to protect from a mix of accounts."""
    with closing(_connect()) as connection:
        return sorted({row[0] for row in connection.execute("SELECT client_company FROM accounts")})
