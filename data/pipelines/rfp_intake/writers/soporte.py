"""The writer of Customer Support, outsourcing (head: Roberto Díaz)."""

from data.pipelines.rfp_intake.writers.base import Writer


class SupportWriter(Writer):
    department_id = "soporte"
    focus = (
        "You are the writer of outsourced customer support. Give one bullet to each of these: the number of agents, the shifts and "
        "coverage hours, and the committed response SLA. State the SLA in one plain sentence and add nothing about it: no condition, "
        "and no remark on how firm it is. Executive search and training programmes for the client's people "
        "belong to other departments."
    )
