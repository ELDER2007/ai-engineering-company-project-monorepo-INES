"""What the agent says about its memory. Written by code from the stored fields, never by a model."""

from __future__ import annotations

from .policy import KINDS, LINES

SAVED = "Guardado. Lo recordaré: «{fact}»"
REJECTED = "De acuerdo, no lo guardo. Queda anotado que lo propuse y que dijiste que no."
EXPIRED = "La propuesta anterior caducó sin respuesta: no he guardado nada."
UNCLEAR = "No entendí un «sí», «no» ni una corrección, así que he descartado la propuesta anterior sin guardar nada."
BLOCKED = "No lo voy a guardar: {why}."
KNOWN = "Eso ya lo tenía anotado."
RETIRED = "Además he retirado, porque nadie lo usaba desde hace {days} días: «{fact}»"
LIMIT = "Hoy ya has aprobado {limit} cambios en la memoria: no he guardado este."
FULL = "La memoria está llena: no he guardado nada. Hay que revisarla antes de añadir más."


def question(proposal: dict) -> str:
    lines = [f"¿Quieres que recuerde esto para la próxima vez? ({KINDS[proposal['kind']]}, {LINES[proposal['business_line']]})", f"«{proposal['fact']}»"]
    if proposal.get("replaced_fact"):
        lines.append(f"Sustituiría a lo que tengo ahora: «{proposal['replaced_fact']}»")
    lines.append("Responde «sí», «no» o «corrige: <el texto correcto>».")
    return "\n".join(lines)


def recalled(memories: list[dict]) -> str:
    return "\n".join(["Lo que tengo anotado (lo aportó alguien del equipo y no está verificado):", *(f"- {item['fact']} ({item['approved_at'][:10]})" for item in memories)])
