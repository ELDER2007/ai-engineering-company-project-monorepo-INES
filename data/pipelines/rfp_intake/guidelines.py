"""Nexova's company guidelines for a proposal (briefing `rfp-recepcion.md`, section 5), as rules a program can check.

Each rule that can be decided by reading the text is decided here, in code, so the same draft always gets the same verdict
and the tests can prove it. A model is only asked about what no rule can see (see ``evaluation.py``). The same rules are
given to the writer, so it knows what it will be judged on.
"""

import re
import unicodedata
from dataclasses import dataclass

GUARANTEE_DAYS = 90
MIN_CLOSING_BUSINESS_DAYS = 15
SLA_HOURS = 24

# Conditions nobody gave: the briefing only names the standard 90-day guarantee, with no refunds, cancellations or free work.
_INVENTED_TERMS = re.compile(r"cancel|reembols|devol|devuel|sin cost[oe]|gratuit|sin cargo|compensa|descuento|reemplaz|sustitu")

# What section 2.1 of the briefing says each department brings to the proposal ("Qué aporta"), with the words that show a section
# deals with each point. It checks that the point is there, not how well it is answered. The SLA of support has its own rule.
CONTENT = {
    "seleccion": (
        ("Roles a cubrir", r"\broles?\b|\bpuestos?\b|\bperfil(?:es)?\b|\bposicion(?:es)?\b|\bvacantes?\b|\bcargos?\b|\bmandos\b"),
        ("Tiempo estimado de cierre", r"\bcierre\b|\bcerra\w*|tiempo (?:estimado )?(?:de|para) (?:contratacion|incorporacion|cubrir)"),
        ("Horas de consultoría necesarias", r"\bhoras?\b.{0,60}\bconsultor|\bconsultor\w*.{0,60}\bhoras?\b"),
    ),
    "capacitacion": (
        ("Programas de formación aplicables", r"\bprogramas?\b|\bcursos?\b|\btaller(?:es)?\b|\bitinerarios?\b|\bmodulos?\b"),
        ("Duración", r"\bduracion\b|\bdura(?:ra|ran)?\b|\bhoras?\b|\bsemanas?\b|\bmeses\b"),
        ("Modalidad", r"\bmodalidad|\bpresencial|\bvirtual|\bonline\b|\ben linea\b|\bhibrid|\ba distancia\b|\bremot"),
    ),
    "soporte": (
        ("Dotación de agentes", r"\bagentes?\b|\bdotacion\b"),
        ("Turnos", r"\bturnos?\b|\bhorarios?\b|24\s*/\s*7|\bcobertura\b"),
    ),
}

# The 24-hour SLA is a commitment: a sentence about it cannot open the door to another time.
_SLA_SUBJECT = re.compile(r"\bsla\b|respuesta.*\b24\s*(?:horas|h)\b|\b24\s*(?:horas|h)\b.*respuesta")
_REFERS_BACK = re.compile(
    r"^\W*(?:(?:este|esta|esto|dicho|dicha)\b|el (?:tiempo|plazo|compromiso|acuerdo)\b)|\b(?:este|dicho) (?:tiempo|plazo|compromiso|sla|acuerdo)\b"
)
_WEAKENED = re.compile(
    r"\bajust\w*|\bflexib\w*|\bnegociab\w*|\borientativ\w*|\baproximad\w*|\bprocura\w*|\bintenta\w*|\btrataremos\b|"
    r"\b(?:puede|pueden|podra|podria) (?:variar|cambiar|modificar\w*|ampliar\w*|extender\w*)|segun (?:sus|las) necesidades|"
    r"\ba convenir\b|\bsujeto a\b|\ben la medida\b"
)

# Saying that it is NOT adjustable is not weakening it: a word above does not count after one of these, within the same clause.
_NEGATION = re.compile(r"\b(?:no|ni|nunca|jamas|sin)\b(?:\s+\w+){0,3}\s*$")

# What shows that a text talks money in each currency. "$" is only taken as dollars: the text is in Spanish and never in pesos.
_CURRENCY_MARKERS = {
    "EUR": re.compile(r"€|\beur\b|\beuros?\b", re.IGNORECASE),
    "USD": re.compile(r"\$|\busd\b|\bd[oó]lar(?:es)?\b", re.IGNORECASE),
}


@dataclass(frozen=True)
class Violation:
    """A rule the draft breaks, and what to change. ``fixable`` is False when rewriting cannot help (nothing in the draft is
    wrong: the information is missing from the RFP), so the section goes to a person at once instead of trying again."""

    rule: str
    problem: str
    fix: str
    fixable: bool = True


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def _sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.!?])\s+|\n+", text) if part.strip()]


def rules_for(department_id: str, currency: str | None) -> list[str]:
    """The rules that apply to the section of this department, in the words the writer is given."""
    money = f"Always say that the price is quoted in {currency}, even while the amount is still to be confirmed." if currency else "The currency cannot be known: the client's headquarters is missing."
    rules = [
        f"State Nexova's standard {GUARANTEE_DAYS}-day satisfaction guarantee (write it as: garantía de satisfacción de {GUARANTEE_DAYS} días).",
        f"{money} Never mention any other currency.",
        "Never name a current client of Nexova as a reference. Do not mention past clients, past projects or experience at all, not even "
        "anonymously: the data given states none, so any such sentence would be invented.",
    ]
    if department_id == "seleccion":
        rules.append(
            f"Never commit to a closing time shorter than {MIN_CLOSING_BUSINESS_DAYS} business days: state it in 'días hábiles' and "
            f"never below {MIN_CLOSING_BUSINESS_DAYS}."
        )
    if department_id == "soporte":
        rules.append(
            f"Say explicitly the response SLA of {SLA_HOURS} hours (write it as: SLA de respuesta de {SLA_HOURS} horas), plainly: add "
            "no condition and no comment about it."
        )
    points = "; ".join(name for name, _ in CONTENT[department_id])
    rules.append(f"Deal with every one of these points: {points}. When the RFP gives no data for one, say it is to be confirmed.")
    return rules


def rule_ids(department_id: str) -> list[str]:
    """The identifiers of the rules that apply to the section of this department (the ``rule`` of a violation is one of them)."""
    ids = ["garantia-90-dias", "moneda-segun-sede", "sin-clientes-sin-anonimizar"]
    if department_id == "seleccion":
        ids.append("cierre-minimo-15-dias-habiles")
    if department_id == "soporte":
        ids.append("sla-24-horas")
    ids.append("formato-seccion")
    return ids


def check(text: str, department_id: str, currency: str | None) -> list[Violation]:
    """Every rule of section 5 that this section breaks. An empty list means it complies with all the checkable ones."""
    found: list[Violation] = []
    sentences = _sentences(text)
    plain = [_plain(sentence) for sentence in sentences]

    if not any(("garant" in s) and re.search(rf"\b{GUARANTEE_DAYS}\s*dias\b|\bnoventa\s*dias\b", s) for s in plain):
        found.append(
            Violation(
                "garantia-90-dias",
                f"Falta la garantía de satisfacción estándar de {GUARANTEE_DAYS} días.",
                f"Añade una frase: «garantía de satisfacción de {GUARANTEE_DAYS} días».",
            )
        )

    # A whole line (a bullet or a paragraph): the invented condition is often in the sentence after the guarantee.
    if any("garant" in line and _INVENTED_TERMS.search(line) for line in (_plain(line) for line in text.splitlines())):
        found.append(
            Violation(
                "garantia-90-dias",
                "La sección añade a la garantía condiciones que Nexova no ha definido (cancelación, reembolso, trabajo sin coste...).",
                f"Di solo «garantía de satisfacción de {GUARANTEE_DAYS} días», sin añadir condiciones ni compensaciones.",
            )
        )

    found += _check_currency(text, currency)

    if department_id == "seleccion":
        found += _check_closing_time(plain)

    if department_id == "soporte":
        if not any(("sla" in s or "respuesta" in s) and re.search(rf"\b{SLA_HOURS}\s*(?:horas|h)\b", s) for s in plain):
            found.append(
                Violation(
                    "sla-24-horas",
                    f"Falta mencionar de forma explícita el SLA de respuesta de {SLA_HOURS} horas.",
                    f"Añade una frase: «SLA de respuesta de {SLA_HOURS} horas».",
                )
            )
        if _sla_is_weakened(text):
            found.append(
                Violation(
                    "sla-24-horas",
                    f"La sección debilita el SLA de respuesta de {SLA_HOURS} horas: dice que puede cambiar o que es aproximado.",
                    f"Deja el SLA de respuesta de {SLA_HOURS} horas como compromiso firme y borra lo que lo condiciona.",
                )
            )

    whole = _plain(text)
    for name, words in CONTENT[department_id]:
        if not re.search(words, whole):
            found.append(
                Violation(
                    "formato-seccion",
                    f"Falta el apartado «{name}», que el briefing pide a este departamento.",
                    f"Añade un punto sobre «{name}»; si la RFP no da el dato, di que está por confirmar.",
                )
            )
    return found


def _sla_is_weakened(text: str) -> bool:
    """A sentence about the SLA, or one that goes on about it in the same line, that makes it negotiable."""
    for line in text.splitlines():
        about_the_sla = False
        for sentence in _sentences(_plain(line)):
            about_the_sla = bool(_SLA_SUBJECT.search(sentence) or (about_the_sla and _REFERS_BACK.search(sentence)))
            if about_the_sla and any(not _NEGATION.search(sentence[: found.start()]) for found in _WEAKENED.finditer(sentence)):
                return True
    return False


def _check_currency(text: str, currency: str | None) -> list[Violation]:
    if currency is None:
        return [
            Violation(
                "moneda-segun-sede",
                "No se puede saber la moneda: la RFP no dice si el cliente tiene sede en España o en Miami.",
                "Hay que confirmar la sede del cliente con él; reescribir la sección no lo resuelve.",
                fixable=False,
            )
        ]
    wrong = [name for name, marker in _CURRENCY_MARKERS.items() if name != currency and marker.search(text)]
    problems = []
    if wrong:
        problems.append(
            Violation(
                "moneda-segun-sede",
                f"La sección menciona {', '.join(wrong)}, pero la moneda de este cliente es {currency}.",
                f"Reescribe todos los precios y menciones de moneda en {currency} y elimina cualquier otra.",
            )
        )
    if not _CURRENCY_MARKERS[currency].search(text):
        problems.append(
            Violation(
                "moneda-segun-sede",
                "La sección no dice en qué moneda se cotiza.",
                f"Indica que el precio se cotiza en {currency}.",
            )
        )
    return problems


# Sentences about an intermediate deliverable (a shortlist, a report): their time is not the closing time of the search.
_INTERMEDIATE = re.compile(r"shortlist|terna|informe|entrevista|preselec")


def _check_closing_time(plain_sentences: list[str]) -> list[Violation]:
    """Only what the section commits to is judged: a section that does not give a closing time breaks nothing."""
    found: list[Violation] = []
    business_days: list[int] = []
    unclear = False
    for sentence in plain_sentences:
        for match in re.finditer(r"(\d+)(?:\s*(?:a|-|–|y)\s*(\d+))?\s*dias\s*habiles", sentence):
            business_days.append(int(match.group(1)))
        if "cierre" in sentence and not _INTERMEDIATE.search(sentence):
            for match in re.finditer(r"(\d+)(?:\s*(?:a|-|–|y)\s*(\d+))?\s*semanas?", sentence):
                business_days.append(int(match.group(1)) * 5)
            # A closing time in plain days cannot be compared with the rule, which is in business days.
            if re.search(r"\d+\s*dias(?!\s*habiles)", sentence):
                unclear = True
    if business_days and min(business_days) < MIN_CLOSING_BUSINESS_DAYS:
        found.append(
            Violation(
                "cierre-minimo-15-dias-habiles",
                f"La sección compromete un cierre de {min(business_days)} días hábiles, menos del mínimo de {MIN_CLOSING_BUSINESS_DAYS}.",
                f"Sube el compromiso de cierre a {MIN_CLOSING_BUSINESS_DAYS} días hábiles como mínimo.",
            )
        )
    if unclear:
        found.append(
            Violation(
                "cierre-minimo-15-dias-habiles",
                "El cierre aparece en días sin decir «hábiles», y la regla se mide en días hábiles.",
                "Exprésalo siempre en «días hábiles».",
            )
        )
    return found
