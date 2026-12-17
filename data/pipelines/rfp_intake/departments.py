"""The departments an RFP can be routed to, as in section 2.1 of the briefing `rfp-recepcion.md`: identifiers, names, leads and what each
one brings to the proposal. Who to ask is fixed here, never written by a model."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Department:
    id: str
    name: str
    lead: str
    handles: str
    looks_for: str
    # "Qué aporta a la propuesta" (section 2.1): what Sales asks the lead for, whatever a model says.
    contributes: tuple[str, ...]


DEPARTMENTS: dict[str, Department] = {
    department.id: department
    for department in (
        Department(
            "seleccion",
            "Talent Selection Operations",
            "Javier Almeida",
            "selection outsourcing and headhunting: filling positions at the client",
            "roles to fill, estimated time to close, consulting hours needed",
            ("Roles a cubrir", "Tiempo estimado de cierre", "Horas de consultoría necesarias"),
        ),
        Department(
            "capacitacion",
            "Corporate Training",
            "Elena Vargas",
            "corporate training: programmes for the client's people",
            "applicable training programmes, duration, modality, number of participants",
            ("Programas de formación aplicables", "Duración", "Modalidad"),
        ),
        Department(
            "soporte",
            "Customer Support (outsourcing)",
            "Roberto Díaz",
            "outsourced customer support: agents who serve the client's customers",
            "number of agents, shifts and coverage hours, committed response SLA",
            ("Dotación de agentes", "Turnos", "SLA de respuesta comprometido"),
        ),
    )
}

# The currency follows the client's headquarters.
CURRENCY_BY_HQ = {"España": "EUR", "Miami": "USD"}
