"""Part 2: the writer of a department's section of the economic proposal.

One writer per active department: the same code with that department's data and rules. It starts from the handoff of part 1
(metadata, overview and the key aspects of the department), never from the PDF, and it writes only what that handoff supports.
When an evaluator rejects the draft, the writer gets the draft back with the concrete problems to fix.
"""

import json

from pydantic import Field

from data.pipelines.rfp_intake import guidelines
from data.pipelines.rfp_intake.agents import Model, _Answer, _ask, _wrap
from data.pipelines.rfp_intake.departments import DEPARTMENTS
from data.pipelines.rfp_intake.handoff import Handoff


class Draft(_Answer):
    content: str = Field(min_length=1)


def context_for(handoff: Handoff, department_id: str) -> dict:
    """What a writer and its evaluators know: the shared facts and the analysis of this department, nothing else."""
    stream = next(stream for stream in handoff.workstreams if stream.department_id == department_id)
    return {
        "metadata": handoff.metadata.model_dump(),
        "currency": handoff.currency,
        "overview": handoff.overview,
        "workstream": stream.model_dump(),
    }


def write_section(model: Model, context: dict, previous: str | None = None, feedback: list[str] | None = None) -> str:
    """The Markdown of the section. With ``previous`` and ``feedback`` it is a revision of that draft."""
    stream = context["workstream"]
    department = DEPARTMENTS[stream["department_id"]]
    rules = "\n".join(f"- {rule}" for rule in guidelines.rules_for(department.id, context["currency"]))
    system = (
        f"You write the section of the economic proposal that belongs to the department {department.name} at Nexova (a human resources "
        f"consultancy), which handles {department.handles}. The proposal answers a request for proposal (RFP) from a client. Write for "
        "the client's decision makers, in Spanish, in a clear and professional tone. "
        "Use only the data given: the client's facts and the analysis of your department. Never invent prices, headcount, number of "
        "agents, training seats, dates or any other figure; when something is not known, say it is to be confirmed with the client or "
        f"with {department.lead}, head of the department. "
        "Do not claim experience, results, certifications or capabilities of Nexova that the data does not state. "
        "State what the company rules require as they word it: add no conditions, compensations, refunds or free work to the guarantee or to any commitment. "
        "Cover what the client asked of your department, and nothing that belongs to another department. "
        f"Cover, as far as the data allows: {'; '.join(department.contributes)}.\n"
        f"Nexova's company rules, which an evaluator will check:\n{rules}\n"
        "Style, which another evaluator will check: short sentences (about 20 words, never more than 40), plain words, between 120 and "
        "300 words, Markdown with a short heading and a few bullet points. Do not number the bullets. "
        'Fields: {"content": "the Markdown of the section"}.'
    )
    message = f"Data of the RFP and of your department:\n{_wrap(json.dumps(context, ensure_ascii=False, indent=1))}"
    if previous and feedback:
        problems = "\n".join(f"- {line}" for line in feedback)
        message += (
            f"\n\nYour previous draft was rejected by the evaluators:\n{_wrap(previous)}\n\nProblems to fix (change what they say, keep "
            f"the rest of the draft as it is):\n{problems}"
        )
    return _ask(model, system, message, Draft).content.strip()
