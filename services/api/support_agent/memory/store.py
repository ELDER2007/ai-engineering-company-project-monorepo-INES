"""The persistent memory: a SQLite file with three tables, and the only functions that read and write them.

* ``memories``: the facts a person approved. Bounded (``MAX_MEMORIES``) and consolidated: a fact already known is not proposed again, a correction REPLACES
  the old one (and the proposal says so before the person answers) and what nobody has used for ``EXPIRE_DAYS`` expires.
* ``removals``: every fact that left the memory: why (``replaced``, ``expired`` or ``withdrawn``), when and by whom.
* ``proposals``: the record of everything that was proposed: what, to whom, the message it came from, the reply, what was decided and when. It is never
  deleted, approved or not. Of what the rules block no text is kept, and a message with personal data or salaries is kept as "[omitted: why]". A person has
  at most ONE proposal pending (the database itself refuses a second one).

``decide`` is the only way into ``memories``: it records the decision and writes the fact in ONE transaction, so there is no memory without who approved it.

Where the file is: ``AGENT_MEMORY_DB``, or ``DATA_DIR/agent/memory.sqlite``, or ``support_agent/memory_data/`` (kept out of git).
"""

from __future__ import annotations

import os
import re
import sqlite3
import uuid
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .policy import plain, sensitive

MAX_MEMORIES = 200
EXPIRE_DAYS = 180  # without being used: it stops being recalled, and is removed at the next approval, which says so
PENDING_MINUTES = 30  # after this an unanswered proposal can no longer be approved: silence never approves
ABANDONED_HOURS = 24  # after this it is closed in the record even if the person never comes back
MAX_APPROVALS_PER_DAY = 10  # per person: nobody rewrites the memory of the team in one sitting
SAME_FACT = 0.6  # share of meaningful words from which two facts of the same kind are about the same thing ("retail" and "finanzas" stay apart)

_SCHEMA = """
CREATE TABLE IF NOT EXISTS memories (id TEXT PRIMARY KEY, kind TEXT NOT NULL, business_line TEXT NOT NULL, fact TEXT NOT NULL,
  approved_by TEXT NOT NULL, approved_at TEXT NOT NULL, proposal_id TEXT NOT NULL, last_used_at TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS removals (memory_id TEXT NOT NULL, fact TEXT NOT NULL, why TEXT NOT NULL, removed_at TEXT NOT NULL, proposal_id TEXT NOT NULL, user_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS proposals (id TEXT PRIMARY KEY, user_id TEXT NOT NULL, kind TEXT, business_line TEXT, fact TEXT, reason TEXT, replaces_id TEXT,
  replaced_fact TEXT, message TEXT, status TEXT NOT NULL, final_fact TEXT, reply TEXT, proposed_at TEXT NOT NULL, decided_at TEXT);
CREATE UNIQUE INDEX IF NOT EXISTS one_pending_per_user ON proposals (user_id) WHERE status = 'pending';
"""
_COMMON = {"para", "como", "sobre", "este", "esta", "estos", "ahora", "siempre", "cliente", "clientes", "ticket", "tickets", "deben", "debe", "antes", "desde",
           "hacia", "entre", "cuando", "donde", "pero", "porque", "tiene", "tienen", "realidad", "horas", "dias", "cuanto", "cuantos", "cuales", "nuestro"}


def database() -> Path:
    if os.environ.get("AGENT_MEMORY_DB"):
        return Path(os.environ["AGENT_MEMORY_DB"])
    if os.environ.get("DATA_DIR"):
        return Path(os.environ["DATA_DIR"]) / "agent" / "memory.sqlite"
    folder = Path(__file__).resolve().parents[1] / "memory_data"
    folder.mkdir(mode=0o700, exist_ok=True)
    (folder / ".gitignore").write_text("*\n", encoding="utf-8")
    return folder / "memory.sqlite"


def _now() -> datetime:
    return datetime.now(timezone.utc)


@contextmanager
def _open():
    """One transaction: all of it is saved, or nothing."""
    path = database()
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    os.close(os.open(path, os.O_WRONLY | os.O_CREAT, 0o600))
    connection = sqlite3.connect(path, timeout=5, isolation_level=None)
    connection.row_factory = sqlite3.Row
    try:
        connection.executescript(_SCHEMA)
        connection.execute("BEGIN IMMEDIATE")
        try:
            yield connection
        except BaseException:
            connection.execute("ROLLBACK")
            raise
        connection.execute("COMMIT")
    finally:
        connection.close()


def words(text: str) -> set[str]:
    # the first six letters, so "resuelve" and "resuelven" are the same word
    return {word[:6] for word in re.findall(r"[a-z0-9]{4,}", plain(text)) if word not in _COMMON}


# ---------------------------------------------------------------- read


def _expired(item: sqlite3.Row | dict) -> bool:
    return _now() - datetime.fromisoformat(item["last_used_at"]) > timedelta(days=EXPIRE_DAYS)


def recall(message: str, limit: int = 3) -> list[dict]:
    """The approved facts that share at least two meaningful words with the message, the closest first. Expired ones are left out; the ones given are
    noted as used, which is what keeps them from expiring."""
    asked = words(message)
    if not asked or not database().exists():
        return []
    with _open() as db:
        kept = [dict(row) for row in db.execute("SELECT * FROM memories ORDER BY approved_at DESC") if not _expired(row)]
        scored = [(len(asked & words(item["fact"])), item) for item in kept]
        found = [item for score, item in sorted(scored, key=lambda pair: -pair[0]) if score >= 2][:limit]
        db.executemany("UPDATE memories SET last_used_at = ? WHERE id = ?", [(_now().isoformat(), item["id"]) for item in found])
    return found


def memories() -> list[dict]:
    with _open() as db:
        return [dict(row) for row in db.execute("SELECT * FROM memories ORDER BY approved_at")]


def _close_abandoned(db: sqlite3.Connection) -> None:
    now = _now()
    db.execute("UPDATE proposals SET status = 'discarded_expired', decided_at = ? WHERE status = 'pending' AND proposed_at < ?",
               (now.isoformat(), (now - timedelta(hours=ABANDONED_HOURS)).isoformat()))


def history() -> list[dict]:
    with _open() as db:
        _close_abandoned(db)
        return [dict(row) for row in db.execute("SELECT * FROM proposals ORDER BY proposed_at")]


def removals(proposal_id: str | None = None) -> list[dict]:
    """What left the memory: all of it, or what one approval removed."""
    with _open() as db:
        rows = db.execute("SELECT * FROM removals WHERE ? IS NULL OR proposal_id = ? ORDER BY removed_at", (proposal_id, proposal_id))
        return [dict(row) for row in rows]


def already_known(fact: str) -> bool:
    """The same fact, said the same or almost: same meaningful words and same figures. "24 horas" and "12 horas" are not the same."""
    said = (words(fact), re.findall(r"\d+", fact))
    return any((words(item["fact"]), re.findall(r"\d+", item["fact"])) == said and not _expired(item) for item in memories())


def pending(user_id: str) -> dict | None:
    """The proposal this person has not answered yet, with ``expired`` set if it is too old to be approved."""
    if not database().exists():
        return None
    with _open() as db:
        row = db.execute("SELECT * FROM proposals WHERE user_id = ? AND status = 'pending' ORDER BY proposed_at DESC LIMIT 1", (user_id,)).fetchone()
    if row is None:
        return None
    return {**dict(row), "expired": _now() - datetime.fromisoformat(row["proposed_at"]) > timedelta(minutes=PENDING_MINUTES)}


# ---------------------------------------------------------------- write


def _same_fact(db: sqlite3.Connection, kind: str, fact: str) -> sqlite3.Row | None:
    new = words(fact)
    best, found = 0.0, None
    for row in db.execute("SELECT * FROM memories WHERE kind = ?", (kind,)):
        old = words(row["fact"])
        share = len(new & old) / len(new | old) if new | old else 0.0
        if share >= SAME_FACT and share > best:
            best, found = share, row
    return found


def _remove(db: sqlite3.Connection, memory: sqlite3.Row, why: str, proposal_id: str, user_id: str) -> None:
    db.execute("DELETE FROM memories WHERE id = ?", (memory["id"],))
    db.execute("INSERT INTO removals VALUES (?, ?, ?, ?, ?, ?)", (memory["id"], memory["fact"], why, _now().isoformat(), proposal_id, user_id))


def withdraw(memory_id: str, user_id: str) -> bool:
    """Take a fact out of the memory (it turned out to be false): who and when stay in ``removals``. ``False`` if there is no such fact."""
    with _open() as db:
        memory = db.execute("SELECT * FROM memories WHERE id = ?", (memory_id,)).fetchone()
        if memory is None:
            return False
        _remove(db, memory, "withdrawn", memory["proposal_id"], user_id)
    return True


def _kept(message: str) -> str:
    why = sensitive(message)
    return f"[omitted: {why}]" if why else message


def propose(user_id: str, kind: str, business_line: str, fact: str, reason: str, message: str) -> dict | None:
    """Record a proposal as pending. Nothing enters the memory here. ``None``, and nothing recorded, if this person still has one to answer."""
    with _open() as db:
        now = _now().isoformat()
        _close_abandoned(db)
        if db.execute("SELECT 1 FROM proposals WHERE user_id = ? AND status = 'pending'", (user_id,)).fetchone():
            return None
        old = _same_fact(db, kind, fact)
        item = {"id": uuid.uuid4().hex, "user_id": user_id, "kind": kind, "business_line": business_line, "fact": fact, "reason": reason,
                "replaces_id": old["id"] if old else None, "replaced_fact": old["fact"] if old else None, "message": _kept(message), "status": "pending", "proposed_at": now}
        db.execute(f"INSERT INTO proposals ({', '.join(item)}) VALUES ({', '.join('?' * len(item))})", tuple(item.values()))
    return item


def record_blocked(user_id: str, why: str) -> None:
    """Something that may never be kept was about to be proposed: that it happened is recorded, its text is not."""
    now = _now().isoformat()
    with _open() as db:
        db.execute("INSERT INTO proposals (id, user_id, reason, status, proposed_at, decided_at) VALUES (?, ?, ?, 'blocked_by_rules', ?, ?)",
                   (uuid.uuid4().hex, user_id, why, now, now))


def decide(proposal_id: str, user_id: str, status: str, reply: str, final_fact: str | None = None) -> str | None:
    """Record what was decided on a pending proposal and, only if it was approved or edited, consolidate it. Gives the status recorded (``approved_not_saved_full``
    when the memory had no room, ``approved_not_saved_limit`` when this person approved too much today), or ``None`` if the proposal was no longer pending.
    Whatever happens the proposal is closed.

    ``status``: ``approved``, ``edited`` (approved with ``final_fact``), ``rejected``, ``discarded_unclear``, ``discarded_expired`` or ``blocked_by_rules``.
    """
    with _open() as db:
        row = db.execute("SELECT * FROM proposals WHERE id = ? AND user_id = ? AND status = 'pending'", (proposal_id, user_id)).fetchone()
        if row is None:
            return None
        approves = status in ("approved", "edited")
        fact = (final_fact if status == "edited" else row["fact"]) if approves else None
        now = _now().isoformat()
        replaced = None
        since = (_now() - timedelta(days=1)).isoformat()
        if approves and db.execute("SELECT COUNT(*) FROM proposals WHERE user_id = ? AND status IN ('approved', 'edited') AND decided_at > ?",
                                   (user_id, since)).fetchone()[0] >= MAX_APPROVALS_PER_DAY:
            status, fact, approves = "approved_not_saved_limit", None, False
        if approves:  # the memory changes: first it is cleaned, and what leaves it is written down
            for memory in db.execute("SELECT * FROM memories").fetchall():
                if _expired(memory):
                    _remove(db, memory, "expired", proposal_id, user_id)
            if row["replaces_id"]:
                replaced = db.execute("SELECT * FROM memories WHERE id = ?", (row["replaces_id"],)).fetchone()
            if not replaced and db.execute("SELECT COUNT(*) FROM memories").fetchone()[0] >= MAX_MEMORIES:
                status, fact, approves = "approved_not_saved_full", None, False  # nothing is deleted on its own to make room
        db.execute("UPDATE proposals SET status = ?, decided_at = ?, final_fact = ?, reply = ? WHERE id = ?",
                   (status, now, fact, "[omitted: blocked by the rules]" if status == "blocked_by_rules" else _kept(reply), proposal_id))
        if approves:
            if replaced:  # the person was told which one would be replaced
                _remove(db, replaced, "replaced", proposal_id, user_id)
            db.execute("INSERT INTO memories VALUES (?, ?, ?, ?, ?, ?, ?, ?)", (uuid.uuid4().hex, row["kind"], row["business_line"], fact, user_id, now, proposal_id, now))
    return status
