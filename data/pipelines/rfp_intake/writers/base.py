"""What the three writers of part 2 share: how a model is asked for a section and how a rejected draft comes back to it.

Each department has its own writer (its own class, in its own file, with its own instructions and its own node in the graph).
A writer starts from the handoff of part 1 (metadata, overview and the key aspects of its department), never from the PDF,
and writes only what that handoff supports.
"""

import json
from typing import ClassVar

from pydantic import Field

from data.pipelines.rfp_intake import guidelines
from data.pipelines.rfp_intake.agents import Model, _Answer, _ask, _wrap
from data.pipelines.rfp_intake.departments import DEPARTMENTS


class Draft(_Answer):
    content: str = Field(min_length=1)


class Writer:
    """The generator of the section of one department."""

    department_id: ClassVar[str]
    # What only this writer is told.
    focus: ClassVar[str]

    @property
    def name(self) -> str:
        """The name of its node in the graph."""
        return f"writer_{self.department_id}"

    def instructions(self, currency: str | None) -> str:
        department = DEPARTMENTS[self.department_id]
        rules = "\n".join(f"- {rule}" for rule in guidelines.rules_for(department.id, currency))
        return (
            f"You write the section of the economic proposal that belongs to the department {department.name} at Nexova (a human resources "
            f"consultancy), which handles {department.handles}. The proposal answers a request for proposal (RFP) from a client. Write for "
            "the client's decision makers, in Spanish, in a clear and professional tone. "
            "Use only the data given: the client's facts and the analysis of your department. Never invent prices, headcount, number of "
            "agents, training seats, dates or any other figure; when something is not known, say it is to be confirmed with the client or "
            f"with {department.lead}, head of the department. "
            "Do not claim experience, results, certifications or capabilities of Nexova that the data does not state. "
            "State what the company rules require as they word it: add no conditions, compensations, refunds or free work to the guarantee or to any commitment. "
            "Cover what the client asked of your department, including any date or deadline they set for it, and nothing that belongs to "
            "another department.\n"
            f"{self.focus}\n"
            f"Nexova's company rules, which an evaluator will check:\n{rules}\n"
            "Style, which another evaluator will check: short sentences (about 20 words, never more than 40), plain words, between 120 and "
            "300 words, Markdown with a short heading and a few bullet points. Do not number the bullets. "
            'Fields: {"content": "the Markdown of the section"}.'
        )

    def write(self, model: Model, context: dict, previous: str | None = None, feedback: list[str] | None = None) -> str:
        """The Markdown of the section. With ``previous`` and ``feedback`` it is a revision of that draft."""
        if context["workstream"]["department_id"] != self.department_id:
            raise ValueError(f"The writer of {self.department_id} cannot write the section of {context['workstream']['department_id']}.")
        message = f"Data of the RFP and of your department:\n{_wrap(json.dumps(context, ensure_ascii=False, indent=1))}"
        if previous and feedback:
            problems = "\n".join(f"- {line}" for line in feedback)
            message += (
                f"\n\nYour previous draft was rejected by the evaluators:\n{_wrap(previous)}\n\nProblems to fix (change what they say, keep "
                f"the rest of the draft as it is):\n{problems}"
            )
        return _ask(model, self.instructions(context["currency"]), message, Draft).content.strip()
