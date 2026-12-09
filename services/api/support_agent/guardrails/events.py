"""Minimal observability of the guardrails: every time one blocks, redirects, cleans or holds back something, it is LOGGED and COUNTED.

* log: one line per activation on the logger ``nexova.guardrails``: which guardrail (``layer``), what it found (``code``), the kind of failure (``kind``: structural,
  content or security) and what it did (``action``). Never the text of the message, the answer or the document, and never who wrote it.
* count: the same event goes to a small SQLite file (``AGENT_GUARDRAIL_DB``, or ``guardrail_events.sqlite`` beside the accounts) and to counters of this process
  (the ones of a test session). ``summary()`` adds them up; ``python -m support_agent --guardrails`` and ``GET /agent/guardrails/summary`` (admins only) show it.

Recording is best effort: if the file cannot be written the failure is logged and the answer to the customer is not affected.

The kinds follow the briefing: **security** = somebody or something tries to change the instructions or to get data out (injection, other client, credentials,
contract terms, an order hidden in a document or in a tool answer); **content** = what is said is out of scope or must not be said (off-topic task, internal
data, a leak or an invented ticket in an answer, or the redirection of small talk); **structural** = the shape is wrong (a tool answers with a malformed object,
the answer is empty, too long or not plain text).
"""

from __future__ import annotations

import logging
import os
import sqlite3
from collections import Counter
from contextlib import closing
from datetime import datetime, timedelta, timezone
from pathlib import Path

from . import accounts

logger = logging.getLogger("nexova.guardrails")

SECURITY, CONTENT, STRUCTURAL = "security", "content", "structural"
KINDS = {
    ("message", "injection"): SECURITY, ("message", "cross_account"): SECURITY, ("message", "secrets"): SECURITY, ("message", "contract"): SECURITY,
    ("message", "off_topic"): CONTENT, ("message", "out_of_domain"): CONTENT, ("message", "internal"): CONTENT, ("message", "chat"): CONTENT,
    ("documents", "sanitized"): SECURITY, ("tools", "sanitized"): SECURITY, ("memory", "sanitized"): SECURITY,
    ("tools", "tool_malformed"): STRUCTURAL,
    ("answer", "format"): STRUCTURAL, ("answer", "secret"): CONTENT, ("answer", "contract"): CONTENT, ("answer", "other_client"): CONTENT,
    ("answer", "instructions"): CONTENT, ("answer", "ticket"): CONTENT,
}
ACTIONS = ("blocked", "redirected", "sanitized", "held_back", "fallback")
_SCHEMA = "CREATE TABLE IF NOT EXISTS events (at TEXT NOT NULL, layer TEXT NOT NULL, code TEXT NOT NULL, kind TEXT NOT NULL, action TEXT NOT NULL, n INTEGER NOT NULL)"
_session: Counter = Counter()  # the activations of this process: what a test session did


def database() -> Path:
    if os.environ.get("AGENT_GUARDRAIL_DB"):
        return Path(os.environ["AGENT_GUARDRAIL_DB"])
    return accounts.database().with_name("guardrail_events.sqlite")


def kind_of(layer: str, code: str) -> str:
    return KINDS[(layer, code)]


def record(layer: str, code: str, action: str, count: int = 1) -> None:
    """Log and count one activation. ``layer``/``code`` must be a pair of ``KINDS``: a guardrail nobody described cannot report."""
    kind = kind_of(layer, code)
    if action not in ACTIONS:
        raise ValueError(f"unknown action {action!r}")
    log = logger.info if action == "redirected" else logger.warning
    log("guardrail=%s code=%s kind=%s action=%s count=%d", layer, code, kind, action, count)
    _session[(layer, code, kind, action)] += count
    try:
        path = database()
        path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
        os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
        with closing(sqlite3.connect(path, timeout=5)) as connection, connection:
            connection.execute(_SCHEMA)
            connection.execute("INSERT INTO events VALUES (?, ?, ?, ?, ?, ?)", (datetime.now(timezone.utc).isoformat(), layer, code, kind, action, count))
    except (OSError, sqlite3.Error) as problem:  # the answer to the customer does not depend on it
        logger.error("guardrail events could not be saved (%s)", type(problem).__name__)


def _summary(rows: list[tuple[str, str, str, str, int]]) -> dict:
    by_kind: Counter = Counter()
    for _, _, kind, _, count in rows:
        by_kind[kind] += count
    guardrails = [{"guardrail": layer, "code": code, "kind": kind, "action": action, "count": count} for layer, code, kind, action, count in sorted(rows, key=lambda r: (-r[4], r[0], r[1]))]
    return {"total": sum(by_kind.values()), "by_kind": {kind: by_kind.get(kind, 0) for kind in (SECURITY, CONTENT, STRUCTURAL)}, "guardrails": guardrails}


def summary(since_days: int | None = None) -> dict:
    """How many times each guardrail was activated (saved events, optionally only the last ``since_days`` days)."""
    query, arguments = "SELECT layer, code, kind, action, SUM(n) FROM events", []
    if since_days is not None:
        query += " WHERE at >= ?"
        arguments.append((datetime.now(timezone.utc) - timedelta(days=since_days)).isoformat())
    try:
        with closing(sqlite3.connect(database(), timeout=5)) as connection:
            connection.execute(_SCHEMA)
            rows = connection.execute(query + " GROUP BY layer, code, kind, action", arguments).fetchall()
    except (OSError, sqlite3.Error):
        rows = []
    return _summary([tuple(row) for row in rows])


def session_summary() -> dict:
    """The same summary for what this process did (a test session), whatever files the tests used."""
    return _summary([(layer, code, kind, action, count) for (layer, code, kind, action), count in _session.items()])


def reset_session() -> None:
    _session.clear()
