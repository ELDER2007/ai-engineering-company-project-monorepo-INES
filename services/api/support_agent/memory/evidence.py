"""Run the two cycles asked as evidence with the REAL agent and write down exactly what came out.

From ``services/api``, with the settings of the RAG in ``.env``, its vector database running and the knowledge base indexed::

    uv run --env-file .env python -m support_agent.memory.evidence

It uses a memory and traces of its own, thrown away at the end: the real memory is not touched. It spends model requests. If a cycle does not go as it should
(the model proposes nothing, the memory changes after a "no") it says so, writes nothing and exits with an error.
"""

from __future__ import annotations

import json
import os
import sys
import tempfile
from datetime import datetime, timezone
from pathlib import Path

from .. import trace
from . import store

OUTPUT = Path(__file__).with_name("EVIDENCE.es.md")
CYCLES = (
    ("Ciclo 1: aprobado, y se nota en una conversación posterior", "sí",
     "En realidad los tickets de nómina para clientes de retail ahora se resuelven en 24 horas, no en 48 como decía el SLA anterior.",
     "¿Cuál es el SLA de nómina para los clientes de retail?"),
    ("Ciclo 2: rechazado, y la memoria no cambia", "no",
     "Ese cliente de finanzas siempre pide que le confirmemos por email antes de cerrar un ticket, aunque el sistema permita cerrarlo directo.",
     "¿Cómo se confirma por email el cierre con el cliente de finanzas?"),
)


def _facts() -> str:
    kept = store.memories()
    return "\n".join(f"- {item['fact']} (aprobó: `{item['approved_by']}`, {item['approved_at'][:19]} UTC)" for item in kept) or "- (vacía)"


def _turn(number: int, user: str, message: str, result: dict) -> str:
    quoted = "\n".join(f"> {line}" for line in result["answer"].splitlines())
    path = " → ".join(step["node"] for step in result["steps"])
    return f"**Turno {number}, usuario `{user}`:** {message}\n\n{quoted}\n\nNodos: `{path}`. Ejecución: `{result['run_id']}`.\n"


def run(folder: Path) -> str:
    written = []
    for title, reply, statement, later in CYCLES:
        before = _facts()
        first = trace.run_agent(statement, folder=folder, user="ana", staff=True)
        if not store.pending("ana"):
            raise RuntimeError(f"{title}: the agent proposed nothing. It answered: {first['answer']}")
        second = trace.run_agent(reply, folder=folder, user="ana", staff=True)
        third = trace.run_agent(later, folder=folder, user="beto", staff=True)  # another person, another conversation
        after = _facts()
        if reply == "no" and after != before:
            raise RuntimeError(f"{title}: the memory changed after a no")
        if reply == "sí" and ("Lo que tengo anotado" not in third["answer"]):
            raise RuntimeError(f"{title}: the approved fact was not used later")
        written += [f"## {title}\n", f"**Memoria antes:**\n\n{before}\n", _turn(1, "ana", statement, first), _turn(2, "ana", reply, second),
                    _turn(3, "beto", later, third), f"**Memoria después:**\n\n{after}\n"]
    record = [{key: item[key] for key in ("status", "user_id", "fact", "message", "reply", "proposed_at", "decided_at")} for item in store.history()]
    model = os.environ.get("GENERATION_MODEL_ID", "?")
    head = [f"# Evidencia: dos ciclos completos de la memoria\n",
            f"Generado por `python -m support_agent.memory.evidence` el {datetime.now(timezone.utc).date()} con el modelo `{model}`. "
            "Las respuestas son las que dio el agente, sin editar. Usa una memoria desechable que empieza vacía.\n"]
    tail = [f"## Registro auditable de las dos propuestas\n\n```json\n{json.dumps(record, ensure_ascii=False, indent=2)}\n```\n"]
    return "\n".join(head + written + tail)


def main(output: Path = OUTPUT) -> int:
    before = os.environ.get("AGENT_MEMORY_DB")
    with tempfile.TemporaryDirectory() as folder:
        os.environ["AGENT_MEMORY_DB"] = str(Path(folder) / "memory.sqlite")
        try:
            text = run(Path(folder) / "traces")
        except (RuntimeError, trace.AgentRunError) as problem:
            print(f"ERROR: {problem}", file=sys.stderr)
            return 1
        finally:
            if before is None:
                os.environ.pop("AGENT_MEMORY_DB", None)
            else:
                os.environ["AGENT_MEMORY_DB"] = before
    output.write_text(text, encoding="utf-8")
    print(f"written: {output}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
