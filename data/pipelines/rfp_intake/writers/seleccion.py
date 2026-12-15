"""The writer of Talent Selection Operations (head: Javier Almeida)."""

from data.pipelines.rfp_intake.writers.base import Writer


class SelectionWriter(Writer):
    department_id = "seleccion"
    focus = (
        "You are the writer of executive search. Give one bullet to each of these: the roles to fill, the estimated time to close "
        "and the consulting hours needed. The closing time and the time of a shortlist or a report are different things: never "
        "present one as the other. Shifts, agents, service levels and training belong to other departments."
    )
