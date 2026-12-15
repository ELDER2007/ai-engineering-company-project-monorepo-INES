"""The writers of part 2: one per department of the briefing, each with its own instructions and its own node in the graph."""

from data.pipelines.rfp_intake.writers.base import Draft, Writer
from data.pipelines.rfp_intake.writers.capacitacion import TrainingWriter
from data.pipelines.rfp_intake.writers.seleccion import SelectionWriter
from data.pipelines.rfp_intake.writers.soporte import SupportWriter

WRITERS: dict[str, Writer] = {writer.department_id: writer for writer in (SelectionWriter(), TrainingWriter(), SupportWriter())}

__all__ = ["WRITERS", "Draft", "SelectionWriter", "SupportWriter", "TrainingWriter", "Writer"]
