"""Part 2: what a writer knows about its section, and how to reach the writer of each department.

The writers themselves are in ``writers/``: one per department. They start from the handoff of part 1, never from the PDF.
"""

from data.pipelines.rfp_intake.agents import Model
from data.pipelines.rfp_intake.handoff import Handoff
from data.pipelines.rfp_intake.writers import WRITERS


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
    """The section of ``context``, written by the writer of its department."""
    return WRITERS[context["workstream"]["department_id"]].write(model, context, previous, feedback)
