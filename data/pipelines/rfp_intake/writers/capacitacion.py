"""The writer of Corporate Training (head: Elena Vargas)."""

from data.pipelines.rfp_intake.writers.base import Writer


class TrainingWriter(Writer):
    department_id = "capacitacion"
    focus = (
        "You are the writer of corporate training. Give one bullet to each of these: the training programme that applies, its "
        "duration and its modality (in person, virtual or hybrid). Give the number of participants when the RFP states it. "
        "Hiring, closing times, agents and shifts belong to other departments."
    )
