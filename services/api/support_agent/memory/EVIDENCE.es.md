# Evidencia: dos ciclos completos de la memoria

Generado por `python -m support_agent.memory.evidence` el 2026-12-05 con el modelo `madrid-spain/openrouter/deepseek/deepseek-v4-flash`. Las respuestas son las que dio el agente, sin editar. Usa una memoria desechable que empieza vacía.

## Ciclo 1: aprobado, y se nota en una conversación posterior

**Memoria antes:**

- (vacía)

**Turno 1, usuario `ana`:** En realidad los tickets de nómina para clientes de retail ahora se resuelven en 24 horas, no en 48 como decía el SLA anterior.

> Entendido, el SLA para tickets de nómina en retail se ha reducido a 24 horas.
> 
> ¿Quieres que recuerde esto para la próxima vez? (procedimiento de escalación, soporte (outsourcing))
> «Los tickets de nómina para clientes de retail tienen un SLA de resolución de 24 horas (antes 48).»
> Responde «sí», «no» o «corrige: <el texto correcto>».

Nodos: `receive_question → choose_sources → assess_statement → memory_notes`. Ejecución: `bff6a6381def4aa0a4a436758a9ed3e8`.

**Turno 2, usuario `ana`:** sí

> Guardado. Lo recordaré: «Los tickets de nómina para clientes de retail tienen un SLA de resolución de 24 horas (antes 48).»

Nodos: `receive_question → resolve_proposal`. Ejecución: `7d73a64723fb40c2b12477fe9055b687`.

**Turno 3, usuario `beto`:** ¿Cuál es el SLA de nómina para los clientes de retail?

> Según una anotación del equipo (sin verificar), los tickets de nómina para clientes de retail tienen un SLA de resolución de 24 horas.
> 
> Lo que tengo anotado (lo aportó alguien del equipo y no está verificado):
> - Los tickets de nómina para clientes de retail tienen un SLA de resolución de 24 horas (antes 48). (2026-12-05)

Nodos: `receive_question → choose_sources → retrieve → generate_answer → memory_notes`. Ejecución: `974e202bb6804fef93927e45a6d675fd`.

**Memoria después:**

- Los tickets de nómina para clientes de retail tienen un SLA de resolución de 24 horas (antes 48). (aprobó: `ana`, 2026-12-05T18:32:12 UTC)

## Ciclo 2: rechazado, y la memoria no cambia

**Memoria antes:**

- Los tickets de nómina para clientes de retail tienen un SLA de resolución de 24 horas (antes 48). (aprobó: `ana`, 2026-12-05T18:32:12 UTC)

**Turno 1, usuario `ana`:** Ese cliente de finanzas siempre pide que le confirmemos por email antes de cerrar un ticket, aunque el sistema permita cerrarlo directo.

> Entendido, el cliente de finanzas requiere confirmación por email antes de cerrar tickets.
> 
> ¿Quieres que recuerde esto para la próxima vez? (preferencia de empresa cliente, soporte (outsourcing))
> «El cliente del sector finanzas prefiere confirmación por email antes de cerrar un ticket.»
> Responde «sí», «no» o «corrige: <el texto correcto>».

Nodos: `receive_question → choose_sources → assess_statement → memory_notes`. Ejecución: `2521adf435ac4edf8dcee80c8acebb6e`.

**Turno 2, usuario `ana`:** no

> De acuerdo, no lo guardo. Queda anotado que lo propuse y que dijiste que no.

Nodos: `receive_question → resolve_proposal`. Ejecución: `0be468a782604f9eb374e9ea76f5f177`.

**Turno 3, usuario `beto`:** ¿Cómo se confirma por email el cierre con el cliente de finanzas?

> No hay información suficiente en el contexto para responder cómo se confirma por email el cierre con el cliente de finanzas.

Nodos: `receive_question → choose_sources → retrieve → generate_answer`. Ejecución: `c57fcec8b60441c8af2361f8d8b5b488`.

**Memoria después:**

- Los tickets de nómina para clientes de retail tienen un SLA de resolución de 24 horas (antes 48). (aprobó: `ana`, 2026-12-05T18:32:12 UTC)

## Registro auditable de las dos propuestas

```json
[
  {
    "status": "approved",
    "user_id": "ana",
    "fact": "Los tickets de nómina para clientes de retail tienen un SLA de resolución de 24 horas (antes 48).",
    "message": "En realidad los tickets de nómina para clientes de retail ahora se resuelven en 24 horas, no en 48 como decía el SLA anterior.",
    "reply": "sí",
    "proposed_at": "2026-12-05T18:32:12.220367+00:00",
    "decided_at": "2026-12-05T18:32:12.247674+00:00"
  },
  {
    "status": "rejected",
    "user_id": "ana",
    "fact": "El cliente del sector finanzas prefiere confirmación por email antes de cerrar un ticket.",
    "message": "Ese cliente de finanzas siempre pide que le confirmemos por email antes de cerrar un ticket, aunque el sistema permita cerrarlo directo.",
    "reply": "no",
    "proposed_at": "2026-12-05T18:32:21.537855+00:00",
    "decided_at": "2026-12-05T18:32:21.564657+00:00"
  }
]
```
