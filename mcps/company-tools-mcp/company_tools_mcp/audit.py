"""One line per tool call, and per request refused: which tool, which client, what result. Never tokens, texts of tickets or emails."""

from __future__ import annotations

import logging
import re

logger = logging.getLogger("nexova.mcp.calls")


def _safe(value: object) -> str:
    """Names come from outside: no spaces or line breaks, so nobody can forge a line of this log."""
    return re.sub(r"[^\w.:@|/-]", "_", str(value))[:80] if value not in (None, "") else "-"


def record(*, tool: object, client: object, subject: object, result: str, target: object = None, milliseconds: float | None = None) -> None:
    logger.info("tool=%s client=%s subject=%s result=%s target=%s ms=%s", _safe(tool), _safe(client), _safe(subject), _safe(result), _safe(target),
                "-" if milliseconds is None else round(milliseconds))
