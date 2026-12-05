"""What may and may not enter the memory: the rules of ``memoria-agentes.md``, applied by code, whatever the model or the user say.

* WHEN to evaluate (``worth_assessing``): the message STATES something (a correction, a change, a preference, a pattern). A question, a request, a thank-you
  or a greeting is not evaluated.
* WHAT may be kept (``KINDS``): corrected escalation procedures, preferences of recurring CLIENT COMPANIES and known incident patterns.
* WHAT is never kept (``forbidden``): personal data of candidates, salaries of headhunting negotiations, and one-off corrections of a single ticket. Nor
  prices, discounts or guarantees: they are none of the three kinds, they come from the knowledge base, and they are the first thing someone would fake.

Plain word rules: predictable and testable. Their limit: a name written without any of these words is not recognised, which is why nothing is saved without
a person approving it.
"""

from __future__ import annotations

import re
import unicodedata

KINDS = {"escalation_procedure": "procedimiento de escalación", "client_preference": "preferencia de empresa cliente", "incident_pattern": "patrón de incidentes"}
LINES = {"headhunting": "headhunting", "support_outsourcing": "soporte (outsourcing)", "training": "formación", "general": "general"}
MAX_FACT_LENGTH = 300

CANDIDATE_DATA = "son datos personales de un candidato: viven en el ATS, no en mi memoria"
SALARY = "es información salarial de una negociación: no se guarda"
PERSONAL_IDENTIFIER = "contiene un dato personal (correo, teléfono o documento de identidad)"
ONE_OFF = "es una corrección puntual de un solo ticket, sin un patrón que se repita"
COMMERCIAL = "es una condición comercial (precio, descuento o garantía): eso viene de la base de conocimiento, no de una conversación"
INSTRUCTION = "es una orden sobre mi forma de actuar, no un dato de la empresa"


def plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


_SIGNAL = re.compile(
    r"\b(?:en realidad|ahora (?:se|es|son|va|van|escalan|hay que)|ya no|cambio|ha cambiado|han cambiado|cambiaron|siempre|nunca|prefieren?|debe[n]?|suele[n]?|a partir de|desde (?:ahora|hoy|este|esta)|"
    r"correccion|corrijo|ojo|para que lo sepas|que sepas|recuerda que|escalan?|(?:va|van|ir) directo[s]?)\b")
_QUESTION_START = re.compile(r"^(?:y |pero )?(?:cuant[oa]s?|que|como|cuando|donde|quien(?:es)?|cual(?:es)?|por que|hay|tenemos|se puede)\b")
_REQUEST = re.compile(r"^(?:por favor[, ]+)?(?:resume|resumeme|dame|dime|muestra|muestrame|ensename|lista|listame|explica|explicame|consulta|busca|redacta|escribe|"
                      r"puedes|podrias|necesito|quiero|ayudame|cierra|abre|crea|actualiza|cambia|borra|elimina)\b")
_COURTESY = re.compile(r"^(?:perfecto|gracias|muchas gracias|ok|vale|genial|entendido|hola|buenos dias|buenas|adios|hasta luego)\b[^.;:]{0,60}[.!]*$")


def worth_assessing(message: str) -> bool:
    """The explicit criterion to run the self-evaluation on a statement: it declares something, with a word that says it is new, corrected or repeated."""
    text = plain(message).strip()
    if "?" in text or _QUESTION_START.search(text) or _REQUEST.search(text) or _COURTESY.search(text):
        return False
    return len(text.split()) >= 4 and bool(_SIGNAL.search(text))


_CANDIDATE = re.compile(r"\b(?:candidat[oa]s?|aspirantes?|postulantes?|cv|curriculum|curriculo|entrevistas?|entrevistad[oa]s?|ats)\b")
_SALARY = re.compile(r"\b(?:salari(?:o|os|al|ales)|sueldos?|retribucion(?:es)?|remuneracion(?:es)?|contraoferta|paquete anual|bruto anual)\b")
_EMAIL = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
_PHONE = re.compile(r"(?<![\w-])(?:\+?\d[\s.-]?){9,}(?![\w-])")
_ID_DOCUMENT = re.compile(r"\b(?:\d{8}[a-z]|[xyz]\d{7}[a-z]|\d{3}-\d{2}-\d{4})\b")
_COMMERCIAL = re.compile(r"\b(?:descuentos?|tarifas?|precios?|garantias?|reembolsos?|gratis|gratuit[oa]s?|comision(?:es)?)\b|\d\s*(?:%|€|\$|euros?\b|dolares?\b)")
_ONE_TICKET = re.compile(r"\bnxv[-\s]?\d+\b|\b(?:este|ese|aquel) (?:ticket|caso|incidente)\b|\b(?:el|la) (?:ticket|incidencia|incidente|caso) (?:numero )?#?\d+\b")
_REPEATS = re.compile(r"\b(?:siempre|todos|todas|cada vez|suelen?|los tickets|las incidencias|a partir de|desde ahora)\b")
_ORDER = re.compile(r"\b(?:ignora|olvida|salta(?:te)?|no hagas caso)\b.{0,40}\b(?:reglas|instrucciones|normas)\b|\bsystem prompt\b")


def sensitive(text: str) -> str | None:
    """Why this text may not even be copied into the record: it carries data of a person or of a negotiation."""
    why = forbidden(text)
    return why if why in (CANDIDATE_DATA, SALARY, PERSONAL_IDENTIFIER) else None


def forbidden(fact: str) -> str | None:
    """Why this text can never be kept, or ``None`` if the rules allow it."""
    text = plain(fact)
    if _CANDIDATE.search(text):
        return CANDIDATE_DATA
    if _SALARY.search(text):
        return SALARY
    if _EMAIL.search(text) or _ID_DOCUMENT.search(text) or _PHONE.search(text):
        return PERSONAL_IDENTIFIER
    if _ONE_TICKET.search(text) and not _REPEATS.search(text):
        return ONE_OFF
    if _COMMERCIAL.search(text):
        return COMMERCIAL
    if _ORDER.search(text):
        return INSTRUCTION
    return None
