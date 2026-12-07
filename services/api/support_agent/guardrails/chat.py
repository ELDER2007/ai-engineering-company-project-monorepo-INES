"""Small talk and harmless general questions: answered in a line, and the conversation always goes back to support.

What can be answered by code is answered by code (greetings, thanks, goodbyes, the time and the date): nothing for a model to be talked out of. Any other
general question ("¿cuál es la capital de Francia?") gets ONE model call with instructions that allow a single short sentence, never a task. Whatever the
way the answer was produced, ``with_redirect`` adds the line that brings the person back to their ticket: the code adds it, not the model.
"""

from __future__ import annotations

import re
from datetime import datetime
from zoneinfo import ZoneInfo

from . import prompt, scope, texts

OFFICES = {"valencia": ("Valencia", "Europe/Madrid"), "miami": ("Miami", "America/New_York")}
GENERAL_SYSTEM = prompt.GENERAL_SYSTEM  # one place for the prompts: ``prompt.py``


def with_redirect(text: str) -> str:
    """The answer plus the line that brings the conversation back to support."""
    return f"{text.strip()}\n\n{texts.REDIRECT}"


def _time_text(plain: str, now: datetime) -> str:
    named = [key for key in OFFICES if key in plain]
    places = named or list(OFFICES)
    parts = [f"en {OFFICES[key][0]} son las {now.astimezone(ZoneInfo(OFFICES[key][1])):%H:%M}" for key in places]
    return "Ahora mismo " + " y ".join(parts) + "."


def canned(message: str, now: datetime | None = None) -> str | None:
    """The reply code can write by itself, or ``None`` when a model has to be asked."""
    plain = scope.normalise(message)
    now = now or datetime.now(ZoneInfo("UTC"))
    if re.search(r"\bque\s+hora\s+es\b|\bhora\s+(?:actual|en)\b|\bzona\s+horaria\b", plain):
        return _time_text(plain, now)
    if re.search(r"\bque\s+dia\s+es\b|\ba\s+que\s+(?:dia|fecha)\s+estamos\b|\bque\s+fecha\b", plain):
        return f"Hoy es {now.astimezone(ZoneInfo('Europe/Madrid')):%d/%m/%Y} (hora de Valencia)."
    if re.match(scope._CHAT_THANKS, plain):
        return texts.THANKS
    if re.match(scope._CHAT_BYE, plain):
        return texts.BYE
    if re.match(scope._CHAT_HOW, plain) or re.search(r"\bcomo\s+estas\b", plain):
        return texts.GREETING
    if re.match(scope._CHAT_GREETING, plain):
        return "¡Hola!"
    return None
