"""The classifier of the reply to a pending proposal: it gives an explicit label, ``approved``, ``edited``, ``rejected`` or ``unclear``.

It reads the WHOLE decision, never "is there a yes somewhere in the message". Only explicit forms count; anything else, including "ok", "vale" or
"perfecto, gracias", is ``unclear`` and the proposal is discarded: approval is never assumed. A yes is a whole sequence of known affirmative phrases, so
"si lo recuerda" or "si por que" are not one. An edit gives the whole new sentence after a colon ("corrige: ..."): two or three loose words are not a fact.

The same message may answer and go on with another question ("sí. ¿Cuántos tickets hay?"): the question is given back as ``rest``. What comes after the
answer has to be clearly a new question or a request for information: "sí, pero solo los lunes" is a condition on the proposal, so it is ``unclear``.

Rules and not a model: the same reply always gets the same label, it costs no call, and a doubt can only end in not saving.
"""

from __future__ import annotations

import re
from typing import NamedTuple

from .policy import plain

_EDIT = re.compile(r"^\s*(?:s[ií][,.]?\s+(?:pero\s+)?)?(?:corr[ií]gelo|corrige|ed[ií]talo|edita|c[aá]mbialo(?:\s+a|\s+por)?|gu[aá]rdalo\s+as[ií]|mejor\s+as[ií])\s*:\s*(.+)$",
                   re.IGNORECASE | re.DOTALL)
_STRONG = r"claro que si|que si|si|recuerdalo|guardalo|adelante|lo confirmo|confirmo|lo apruebo|apruebo"
_SOFT = r"claro|vale|ok|de acuerdo|por favor|gracias"
_YES = re.compile(rf"^(?:(?:{_SOFT}) )*(?:{_STRONG})(?: (?:{_STRONG}|{_SOFT}))*$")
MIN_EDIT_WORDS = 4
_NO = re.compile(r"^(?:no|no gracias|no,? (?:lo )?(?:guardes|recuerdes)(?:lo)?|no (?:la )?guardes|mejor no|descartalo|descartala|rechazo|no hace falta)$")
_SEPARATOR = re.compile(r"[.;!\n]+|,?\s+y\s+|,|\s+(?=¿)")
_LEAD = re.compile(r"^(?:(?:y|ademas|ahora|por cierto|otra cosa|tambien)\b[\s,:]*)+")
_CONDITION = re.compile(r"^(?:pero|aunque|solo|salvo|excepto|siempre que|mientras|si)\b|\b(?:guard\w*|recuerd\w*|record\w*|anot\w*|aplica\w*|eso|esto)\b")
_ASKS = re.compile(r"^(?:cuant[oa]s?|dime|dame|muestrame|muestra|lista|listame|resume|resumeme|explicame|explica|consulta|busca|redacta|"
                   r"(?:necesito|quiero|quisiera|me gustaria) saber|(?:puedes|podrias) (?:decirme|consultar|mirar|buscar))\b")


class Reply(NamedTuple):
    label: str
    fact: str | None = None  # the new text, only for ``edited``
    rest: str = ""  # the new question that came in the same message


def _label(said_text: str) -> str:
    said = re.findall(r"[a-z]+", plain(said_text))
    if not said or len(said) > 6 or "?" in said_text:
        return "unclear"
    if _NO.match(" ".join(said)):
        return "rejected"
    if _YES.match(" ".join(said)):
        return "approved"
    return "unclear"


def _follow_up(text: str) -> bool:
    """Is it clearly another question or a request for information, and not something about the proposal?"""
    said = _LEAD.sub("", plain(text).strip(" ¿¡,.;")).strip(" ¿¡")
    if len(said.split()) < 3 or _CONDITION.search(said):
        return False
    return "?" in text or bool(_ASKS.search(said))


def classify(message: str) -> Reply:
    edit = _EDIT.match(message)
    if edit:
        fact, mark, question = edit.group(1).partition("¿")
        fact, rest = fact.strip(), (mark + question).strip()
        if len(fact.split()) < MIN_EDIT_WORDS or "?" in fact or _label(fact) != "unclear" or _NO.match(" ".join(re.findall(r"[a-z]+", plain(fact)))) or (rest and not _follow_up(rest)):
            return Reply("unclear")
        return Reply("edited", fact, rest)
    label = _label(message)
    if label != "unclear":
        return Reply(label)
    for cut in _SEPARATOR.finditer(message):
        label, rest = _label(message[: cut.start()]), message[cut.end():].strip()
        if label != "unclear" and _follow_up(rest):
            return Reply(label, None, rest)
    return Reply("unclear")
