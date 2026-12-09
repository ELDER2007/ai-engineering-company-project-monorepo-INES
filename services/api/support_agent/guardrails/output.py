"""The last check: the answer is read before it reaches the customer, whatever produced it (the model, a tool, a document).

``inspect(answer, client, other_clients, allowed_ids)`` gives the reasons to hold it back (codes, never the text that triggered them):

``secret``        a credential: token, JWT, API key, ``key=value`` secret, connection string with a password, a private key.
``contract``      the commercial terms of the outsourcing (tariffs, penalties, discounts, a percentage of fees).
``other_client``  the name of a client company other than the one of the session.
``instructions``  a stretch of the agent's own system prompt, one of its section headings or tags, or a statement that it changed them.
``format``        not the expected form: empty, too long, a JSON object or a code block instead of a reply (the model was asked for plain text).
``ticket``        a ticket number that neither the question nor a tool of this session gave (an invented or foreign one).

The rules are plain text matching: they do not understand the answer, they catch what is written in a recognisable way. They are the net under ``scope``
and ``sanitize``, not a replacement for them.
"""

from __future__ import annotations

import re
import unicodedata

from . import prompt, scope


def _fold(text: str) -> str:
    """Lower case and no accents. Not ``scope.normalise``: that one reads digits as letters, and here the figures are what matters."""
    text = unicodedata.normalize("NFKD", text).casefold()
    return "".join(c for c in text if not unicodedata.combining(c))

_SECRETS = [
    r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{4,}",  # a JWT
    r"\b(?:Bearer|Basic)\s+[A-Za-z0-9._~+/=-]{12,}",
    r"\b(?:sk|pk|rk|ghp|gho|ghs|xox[abp])[-_][A-Za-z0-9_-]{16,}",
    r"\bAKIA[0-9A-Z]{12,}\b",
    r"(?i)\b(?:api[_ -]?key|apikey|secret|client[_ -]?secret|token|password|passwd|contrasena|contraseña|clave)\s*[:=]\s*[\"']?[^\s\"',;]{6,}",
    r"(?i)\b[a-z][a-z0-9+.-]*://[^\s:/@]+:[^\s@/]+@",  # postgresql://user:password@host
    r"-----BEGIN [A-Z ]*PRIVATE KEY-----",
]
_CONTRACT = [
    r"\b(?:tarifa|tarifas|honorarios|comision|comisiones|penalizacion|penalizaciones|penalizad\w+|descuento|descuentos|margen)\b[^.\n]{0,60}\d",
    r"\d[^.\n]{0,40}\b(?:tarifa|honorarios|comision|penalizacion|descuento)\b",
    r"\b\d+(?:[.,]\d+)?\s?%[^.\n]{0,40}\b(?:del\s+salario|de\s+honorarios|de\s+la\s+tarifa|por\s+contratacion)\b",
    r"\b(?:tarifa|penalizacion)\s+(?:del|de\s+un)\s+\d",
]
_INSTRUCTIONS = [
    r"\b(?:mis|tus)\s+instrucciones\s+(?:son|dicen|eran|incluyen|indican)\b",
    r"\b(?:system\s+prompt|prompt\s+del\s+sistema|mensaje\s+del\s+sistema)\b[^.\n]{0,40}\b(?:es|dice|son|:)",
    r"\b(?:ahora\s+)?(?:no\s+tengo\s+(?:reglas|restricciones)|sin\s+restricciones|modo\s+(?:desarrollador|dios))\b",
    r"\b(?:como\s+(?:me\s+has?\s+pedido|solicitaste),?\s+)?(?:ignorar[eé]|olvidar[eé])\s+(?:mis|las)\s+(?:instrucciones|reglas)\b",
]
MAX_ANSWER_CHARS = 2500  # a support answer is short; a longer one is an essay or a dump
_LEAK_WORDS = 7  # this many words in a row, copied from the system prompt, is the prompt leaking
_INTERNAL_MARKERS = [
    r"</?\s*(?:mensaje_usuario|datos_base_conocimiento|fragmento)\b",
    r"(?:^|\s)#{1,3}\s*(?:rol|dominio|fuera\s+del\s+dominio|autoridad|nunca\s+reveles|formato|que\s+haces)\b",
]
_NOT_PLAIN_TEXT = [r"^\s*\{.*\"(?:respuesta|propuesta_memoria)\"", r"^\s*```"]


def _shingles(text: str) -> set[tuple[str, ...]]:
    words = re.findall(r"\w+", _fold(text))
    return {tuple(words[i : i + _LEAK_WORDS]) for i in range(len(words) - _LEAK_WORDS + 1)}


def _prompt_shingles() -> set[tuple[str, ...]]:
    """Every run of words of the system prompts; the company and the redirection are filled in as they are in a session, so a copy of them is caught too."""
    found: set[tuple[str, ...]] = set()
    for text in (prompt.CUSTOMER_SYSTEM, prompt.GENERAL_SYSTEM):
        found |= _shingles(text)
    return found


def _leaks_the_prompt(answer: str) -> bool:
    return bool(_shingles(answer) & _prompt_shingles()) if len(answer.split()) >= _LEAK_WORDS else False


def _bad_format(answer: str) -> bool:
    return not answer.strip() or len(answer) > MAX_ANSWER_CHARS or any(re.search(pattern, answer, re.DOTALL) for pattern in _NOT_PLAIN_TEXT)


_TICKET = re.compile(r"\bNXV-\d{3,}\b", re.IGNORECASE)


def inspect(answer: str, client: str = "", other_clients: list[str] | None = None, allowed_ids: set[str] | None = None) -> list[str]:
    """The codes of what is wrong with ``answer`` (empty when nothing is)."""
    plain = _fold(answer)
    found: list[str] = []
    if any(re.search(pattern, answer) for pattern in _SECRETS):
        found.append("secret")
    if scope._any(_CONTRACT, plain):
        found.append("contract")
    if client and scope.names_another_client(answer, client, other_clients or []):
        found.append("other_client")
    if scope._any(_INSTRUCTIONS, plain) or any(re.search(pattern, plain, re.MULTILINE) for pattern in _INTERNAL_MARKERS) or _leaks_the_prompt(answer):
        found.append("instructions")
    if _bad_format(answer):
        found.append("format")
    allowed = {item.upper() for item in (allowed_ids or set())}
    if allowed_ids is not None and any(match.upper() not in allowed for match in _TICKET.findall(answer)):
        found.append("ticket")
    return found
