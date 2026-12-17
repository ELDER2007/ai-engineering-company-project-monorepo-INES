"""Part 2: the three evaluators of a drafted section, and the structured result they leave.

    readability  - program: sentence length and the scores of py-readability-metrics
    relevance    - program + model: does the section answer what the RFP asks of this department, without inventing figures?
    compliance   - program (guidelines.py) + model only to spot clients named as references

They run in parallel over the same draft. Each returns a ``CriterionResult``; the three together make the
``EvaluationResult`` that goes back to the writer as feedback or on to part 3.
"""

import json
import re
from typing import Literal

from pydantic import BaseModel, Field

from data.pipelines.rfp_intake import guidelines
from data.pipelines.rfp_intake.agents import Model, _ask, _wrap, _Answer, is_in, numbers

Criterion = Literal["readability", "relevance", "compliance"]

MIN_WORDS = 60
MAX_WORDS = 450
MAX_AVERAGE_SENTENCE_WORDS = 25
MAX_SENTENCE_WORDS = 45
# Gunning Fog is only a backstop: its formula was designed for English, so a Spanish text gets a higher number than its
# difficulty deserves. The sentence lengths above are what decides.
MAX_GUNNING_FOG = 24.0


class Issue(BaseModel):
    """One thing to change. ``fix`` is what the writer is told to do; ``fixable`` False means rewriting cannot solve it."""

    rule: str
    problem: str
    fix: str
    fixable: bool = True


class CriterionResult(BaseModel):
    """What one evaluator returns, before the three are put together in the ``EvaluationResult``."""

    criterion: Criterion
    passed: bool
    issues: list[Issue] = Field(default_factory=list)
    # The figures the verdict is based on (word counts, scores...), so a person can see why.
    details: dict = Field(default_factory=dict)
    score: float | None = None
    missing_aspects: list[str] = Field(default_factory=list)
    rule_ids: list[str] = Field(default_factory=list)


# The structured evaluation result of the ticket ("EvaluationResult"). Names follow it, with ``pass`` written ``passed``
# (``pass`` is a reserved word in Python): section/department id, one block per criterion, overall verdict and the feedback.


class ReadabilityResult(BaseModel):
    passed: bool
    # Gunning Fog of py-readability-metrics; None when the section has fewer than 100 words (the library needs them).
    score: float | None = None
    # Every figure behind the verdict: words, sentence lengths, Flesch, Flesch-Kincaid, Gunning Fog, and a note.
    details: dict = Field(default_factory=dict)
    issues: list[Issue] = Field(default_factory=list)


class RelevanceResult(BaseModel):
    passed: bool
    # What the RFP asks of the department and the section leaves out (figures of the client, and what the model found missing).
    missing_aspects: list[str] = Field(default_factory=list)
    details: dict = Field(default_factory=dict)
    issues: list[Issue] = Field(default_factory=list)


class ComplianceResult(BaseModel):
    passed: bool
    # The company rules (section 5 of the briefing) that apply to this department and were checked.
    rule_ids: list[str] = Field(default_factory=list)
    # The rules the section breaks, each with the problem and what to change (``rule`` is the id of the rule).
    violations: list[Issue] = Field(default_factory=list)
    details: dict = Field(default_factory=dict)


class EvaluationResult(BaseModel):
    department_id: str
    iteration: int
    readability: ReadabilityResult
    relevance: RelevanceResult
    compliance: ComplianceResult
    overall_pass: bool
    # Concrete and actionable: one line per problem, with what to do. This is what the writer receives.
    feedback_for_generator: str = ""

    @property
    def issues(self) -> list[Issue]:
        return [*self.readability.issues, *self.relevance.issues, *self.compliance.violations]

    @property
    def fixable(self) -> bool:
        """False when something failed that a rewrite cannot fix: asking the writer again would only waste requests."""
        return all(issue.fixable for issue in self.issues)


def combine(department_id: str, iteration: int, criteria: list[CriterionResult]) -> EvaluationResult:
    found = {result.criterion: result for result in criteria}
    readability, relevance, compliance = found["readability"], found["relevance"], found["compliance"]
    lines = [f"[{issue.rule}] {issue.problem} {issue.fix}" for result in criteria for issue in result.issues if issue.fixable]
    return EvaluationResult(
        department_id=department_id,
        iteration=iteration,
        readability=ReadabilityResult(passed=readability.passed, score=readability.score, details=readability.details, issues=readability.issues),
        relevance=RelevanceResult(passed=relevance.passed, missing_aspects=relevance.missing_aspects, details=relevance.details, issues=relevance.issues),
        compliance=ComplianceResult(passed=compliance.passed, rule_ids=compliance.rule_ids, violations=compliance.issues, details=compliance.details),
        overall_pass=all(result.passed for result in criteria),
        feedback_for_generator="\n".join(lines),
    )


def feedback(result: EvaluationResult) -> list[str]:
    """What the writer is told, one line per problem."""
    return result.feedback_for_generator.splitlines()


# ================================================================ helpers


def _plain_text(markdown: str) -> str:
    """The prose of a Markdown draft: no headings marks, bullets or emphasis, so counts are not inflated by them."""
    text = re.sub(r"^\s{0,3}#{1,6}\s*", "", markdown, flags=re.MULTILINE)
    text = re.sub(r"^\s*(?:[-*+]|\d+[.)])\s+", "", text, flags=re.MULTILINE)
    return re.sub(r"[*_`>|]", "", text).strip()


def _sentence_lengths(text: str) -> list[int]:
    parts = re.split(r"(?<=[.!?:;])\s+|\n+", text)
    return [len(re.findall(r"\w+", part)) for part in parts if re.search(r"\w", part)]


# ================================================================ 1. readability


def evaluate_readability(draft: str, iteration: int = 1) -> CriterionResult:
    # Imported here: the library (and the PDF reader that metrics.py also loads) is only needed to measure readability.
    from data.pipelines.rfp_intake.metrics import MINIMUM_WORDS, readability_metrics

    text = _plain_text(draft)
    lengths = _sentence_lengths(text)
    words = sum(lengths)
    average = round(words / len(lengths), 1) if lengths else 0.0
    longest = max(lengths, default=0)
    scores = readability_metrics(text) if words >= MINIMUM_WORDS else {}
    fog = scores.get("gunning_fog")
    details = {
        "word_count": words,
        "sentences": len(lengths),
        "average_sentence_words": average,
        "longest_sentence_words": longest,
        "flesch": scores.get("flesch"),
        "flesch_kincaid": scores.get("flesch_kincaid"),
        "gunning_fog": fog,
        "note": scores.get("note", "Menos de 100 palabras: sin puntuaciones de la librería; decide la longitud de las frases."),
    }
    issues = []
    if words < MIN_WORDS:
        issues.append(Issue(rule="legibilidad-longitud", problem=f"La sección tiene {words} palabras, es demasiado corta.", fix=f"Desarróllala hasta al menos {MIN_WORDS} palabras con lo que sí consta en la RFP."))
    if words > MAX_WORDS:
        issues.append(Issue(rule="legibilidad-longitud", problem=f"La sección tiene {words} palabras, es demasiado larga.", fix=f"Redúcela a un máximo de {MAX_WORDS} palabras."))
    if average > MAX_AVERAGE_SENTENCE_WORDS or longest > MAX_SENTENCE_WORDS:
        issues.append(
            Issue(
                rule="legibilidad-frases",
                problem=f"Las frases son largas (media de {average} palabras, la más larga de {longest}).",
                fix=f"Divide las frases largas: media de {MAX_AVERAGE_SENTENCE_WORDS} palabras como máximo y ninguna de más de {MAX_SENTENCE_WORDS}.",
            )
        )
    if fog is not None and fog > MAX_GUNNING_FOG:
        issues.append(Issue(rule="legibilidad-puntuacion", problem=f"El índice Gunning Fog es {fog}, demasiado alto.", fix="Usa palabras más cortas y frases más simples."))
    return CriterionResult(criterion="readability", passed=not issues, issues=issues, details=details, score=fog)


# ================================================================ 2. relevance


class _Relevance(_Answer):
    covers_what_the_rfp_asks: bool
    covered: list[str] = Field(default_factory=list)
    missing_aspects: list[str] = Field(default_factory=list)
    problems: list[dict] = Field(default_factory=list)


def _drop_markers(draft: str) -> str:
    """The numbers of a draft that are its own formatting (list numbers) are not figures."""
    return re.sub(r"^\s*\d+[.)]\s+", "", draft, flags=re.MULTILINE)


# Claims about the past of Nexova. Part 1 never gives any, so the writer can only have invented it. "Experiencia de cliente" or the
# years of experience a role asks for are not claims, and do not match.
_CLAIMED_EXPERIENCE = re.compile(
    r"\bhemos (?:trabajado|acompa[ñn]ado|ayudado|apoyado|gestionado|colaborado|implementado)\b|"
    r"\b(?:nuestra (?:\w+ )?(?:experiencia|trayectoria)|(?:contamos|nexova cuenta) con (?:\w+ ){0,4}experiencia)\b|"
    r"\bproyectos similares\b|\bcasos? de [eé]xito\b|\bclientes como\b",
    re.IGNORECASE,
)


def evaluate_relevance(model: Model, draft: str, context: dict, department_id: str, iteration: int = 1) -> CriterionResult:
    """``context`` is what part 1 knows: ``metadata``, ``overview``, and the ``workstream`` of this department."""
    stream = context["workstream"]
    aspects = stream["key_aspects"]
    issues: list[Issue] = []

    # Program: every figure of the draft has to come from the analysis of the RFP, and every figure the RFP gave has to appear.
    known = numbers(_flat(context)) | {str(guidelines.GUARANTEE_DAYS), str(guidelines.SLA_HOURS), str(guidelines.MIN_CLOSING_BUSINESS_DAYS)}
    invented = sorted(numbers(_drop_markers(draft)) - known)
    if invented:
        issues.append(
            Issue(
                rule="pertinencia-cifras-inventadas",
                problem=f"La sección cita cifras que no están en la RFP ni en el análisis: {', '.join(invented)}.",
                fix="Quita esas cifras. Si falta un dato, escribe que está por confirmar con el cliente o con el responsable del departamento.",
            )
        )
    claim = _CLAIMED_EXPERIENCE.search(draft)
    if claim and claim.group(0).casefold() not in _flat(context).casefold():
        issues.append(
            Issue(
                rule="pertinencia-experiencia-inventada",
                problem=f"La sección afirma experiencia o clientes anteriores de Nexova («{claim.group(0)}») que no constan en los datos.",
                fix="Borra esa frase. No menciones experiencia, proyectos ni clientes anteriores.",
            )
        )
    missing = [f"{figure['what']}: {figure['value']}" for figure in aspects.get("figures", []) if numbers(figure["value"]) and not numbers(figure["value"]) <= numbers(_drop_markers(draft))]
    if missing:
        issues.append(
            Issue(
                rule="pertinencia-cifras-del-cliente",
                problem=f"Faltan cifras que el cliente pide: {'; '.join(missing)}.",
                fix="Incluye esas cifras tal como figuran en la RFP.",
            )
        )

    # Model: does it answer what this department has to answer?
    company_rules = "\n".join(f"- {rule}" for rule in guidelines.rules_for(department_id, context["currency"]))
    system = (
        f"You are the relevance evaluator of the first draft of an economic proposal at Nexova. You judge ONE section, written by the "
        f"department '{stream['department_name']}', against what the client asked in the RFP. The draft is built only from the analysis "
        "you are given, so it covers what the RFP asks when it answers the department's tasks and the client's figures and states as "
        "pending whatever the analysis leaves open, instead of assuming it. Judge only that, and whether the section promises services "
        "the client did not ask for or that belong to another department, or claims experience or results of Nexova that the data "
        "does not state. "
        "Do NOT ask for anything the analysis cannot support (prices, milestones, schedules, a detailed breakdown): leaving it pending "
        "is correct. Do NOT count against the section the company rules below: Nexova requires them in every proposal even when the "
        f"client did not ask for them.\nCompany rules:\n{company_rules}\n"
        'Fields: {"covers_what_the_rfp_asks": boolean, "covered": [short strings in Spanish], "missing_aspects": [what the RFP asks '
        'of this department that the section leaves out, short strings in Spanish], "problems": [{"problem": "what is wrong, '
        'in Spanish", "fix": "what to change, in Spanish"}]}. Leave "missing_aspects" and "problems" empty when it covers what the '
        'RFP asks.'
    )
    message = f"What the RFP asks of this department:\n{_wrap(_dump(context))}\n\nSection to judge:\n{_wrap(draft)}"
    verdict = _ask(model, system, message, _Relevance)
    advice = []
    for found in verdict.problems:
        if isinstance(found, dict) and str(found.get("problem", "")).strip():
            advice.append(Issue(rule="pertinencia-alcance", problem=str(found["problem"]).strip(), fix=str(found.get("fix") or "Corrígelo.").strip()))
    if not verdict.covers_what_the_rfp_asks:
        # A "no" is what fails the section. When it says "yes", what it lists is only advice, kept in the details.
        if not advice and verdict.missing_aspects:
            advice = [Issue(rule="pertinencia-alcance", problem=f"Falta responder a: {'; '.join(verdict.missing_aspects)}.", fix="Incluye esos aspectos, o di que están por confirmar si la RFP no da datos.")]
        issues += advice or [Issue(rule="pertinencia-alcance", problem="La sección no responde a lo que la RFP pide a este departamento.", fix="Responde a las tareas y cifras de la RFP para este departamento.")]
    details = {
        "covered": verdict.covered,
        "advice": [] if not verdict.covers_what_the_rfp_asks else [f"{found.problem} {found.fix}" for found in advice],
        "figures_in_draft_not_in_rfp": invented,
        "figures_of_the_client_missing": missing,
    }
    missing_aspects = [*missing, *verdict.missing_aspects] if (missing or not verdict.covers_what_the_rfp_asks) else missing
    return CriterionResult(criterion="relevance", passed=not issues, issues=issues, details=details, missing_aspects=missing_aspects)


def _flat(context: dict) -> str:
    return json.dumps(context, ensure_ascii=False)


def _dump(context: dict) -> str:
    return json.dumps(context, ensure_ascii=False, indent=1)


# ================================================================ 3. compliance


class _References(_Answer):
    client_names_used_as_reference: list[str] = Field(default_factory=list)


# Words that show the draft talks about other clients or past work; without any of them there is nothing to name.
_REFERENCE_WORDS = re.compile(r"\breferenc|caso de [eé]xito|casos de [eé]xito|hemos trabajado|hemos acompa|clientes como|trabajamos con|experiencia (?:con|en)|hemos (?:ayudado|apoyado)", re.IGNORECASE)


def evaluate_compliance(model: Model, draft: str, department_id: str, currency: str | None, client_name: str | None, iteration: int = 1) -> CriterionResult:
    issues = [Issue(rule=found.rule, problem=found.problem, fix=found.fix, fixable=found.fixable) for found in guidelines.check(draft, department_id, currency)]
    asked_the_model = bool(_REFERENCE_WORDS.search(draft))
    names: list[str] = []
    if asked_the_model:
        system = (
            "You check a section of a commercial proposal. List every company or organisation that the section names as a reference, "
            "example or past client of the proposing firm (Nexova). Do not list the firm itself, and do not list the prospective client "
            "that the proposal is addressed to. An anonymised mention such as 'cliente del sector retail' is not a name. "
            'Fields: {"client_names_used_as_reference": [exact names as written in the section]}.'
        )
        listed = _ask(model, system, _wrap(draft), _References).client_names_used_as_reference
        # Only what is really written in the section counts, and the prospect itself is not a reference.
        names = [name for name in listed if is_in(name, draft) and not (client_name and is_in(name, client_name))]
    for name in names:
        issues.append(
            Issue(
                rule="sin-clientes-sin-anonimizar",
                problem=f"La sección cita a «{name}» como referencia sin anonimizar.",
                fix="Quita esa referencia: no se citan clientes por su nombre, y los datos no dan ninguna experiencia que contar ni como «cliente del sector retail».",
            )
        )
    details = {"rules_checked": guidelines.rules_for(department_id, currency), "currency": currency, "reference_check_by_model": asked_the_model}
    return CriterionResult(criterion="compliance", passed=not issues, issues=issues, details=details, rule_ids=guidelines.rule_ids(department_id))
