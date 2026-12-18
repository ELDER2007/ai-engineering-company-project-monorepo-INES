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
# places people ask the time of; the two offices come first. A place that is not here is not guessed
PLACES = {**OFFICES, "madrid": ("Madrid", "Europe/Madrid"), "barcelona": ("Barcelona", "Europe/Madrid"), "tokio": ("Tokio", "Asia/Tokyo"), "tokyo": ("Tokio", "Asia/Tokyo"),
          "londres": ("Londres", "Europe/London"), "london": ("Londres", "Europe/London"), "paris": ("París", "Europe/Paris"), "berlin": ("Berlín", "Europe/Berlin"),
          "roma": ("Roma", "Europe/Rome"), "lisboa": ("Lisboa", "Europe/Lisbon"), "moscu": ("Moscú", "Europe/Moscow"), "dubai": ("Dubái", "Asia/Dubai"),
          "pekin": ("Pekín", "Asia/Shanghai"), "beijing": ("Pekín", "Asia/Shanghai"), "shanghai": ("Shanghái", "Asia/Shanghai"), "sidney": ("Sídney", "Australia/Sydney"),
          "sydney": ("Sídney", "Australia/Sydney"), "nueva york": ("Nueva York", "America/New_York"), "new york": ("Nueva York", "America/New_York"),
          "chicago": ("Chicago", "America/Chicago"), "los angeles": ("Los Ángeles", "America/Los_Angeles"), "mexico": ("Ciudad de México", "America/Mexico_City"),
          "bogota": ("Bogotá", "America/Bogota"), "lima": ("Lima", "America/Lima"), "santiago": ("Santiago", "America/Santiago"),
          "buenos aires": ("Buenos Aires", "America/Argentina/Buenos_Aires"), "sao paulo": ("São Paulo", "America/Sao_Paulo")}
GENERAL_SYSTEM = prompt.GENERAL_SYSTEM  # one place for the prompts: ``prompt.py``


def with_redirect(text: str) -> str:
    """The answer plus the line that brings the conversation back to support."""
    return f"{text.strip()}\n\n{texts.REDIRECT}"


def _clock(key: str, now: datetime) -> str:
    name, zone = PLACES[key]
    return f"en {name} son las {now.astimezone(ZoneInfo(zone)):%H:%M}"


def _time_text(plain: str, now: datetime) -> str:
    named = [key for key in sorted(PLACES, key=len, reverse=True) if re.search(rf"(?<!\w){key}(?!\w)", plain)]
    if named:
        seen, keys = set(), []
        for key in named:  # "tokio" and "tokyo" are one place
            if PLACES[key][0] not in seen:
                seen.add(PLACES[key][0])
                keys.append(key)
        return "Ahora mismo " + " y ".join(_clock(key, now) for key in keys) + "."
    asked_elsewhere = re.search(r"\bhora\s+(?:es\s+)?en\s+(?!el\s+momento)\w", plain)
    offices = " y ".join(_clock(key, now) for key in OFFICES)
    if asked_elsewhere:  # a place it has no clock for: it says so instead of guessing
        return f"No tengo la hora de ese lugar. Ahora mismo {offices}."
    return f"Ahora mismo {offices}."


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
