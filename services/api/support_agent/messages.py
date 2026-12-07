"""What the agent says about live data. Written here from the fields of the services, not by a model: nothing can be invented."""

from __future__ import annotations

from .guardrails.texts import NO_ACCOUNT as NO_CLIENT  # a customer whose account is linked to no company sees no ticket

STATUS = {"open": "abierto", "in_progress": "en curso", "resolved": "resuelto", "discarded": "descartado"}
CATEGORY = {"TECHNICAL": "técnica", "BILLING": "facturación", "ACCESS": "accesos", "HR_QUERY": "consulta de RR. HH.", "COMPLAINT": "queja"}
ORIGIN = {"customer": "cliente", "branch": "sede", "internal": "interno"}
CANNOT_CONFIRM_TICKET = "No pude confirmar el estado de ese ticket ahora mismo. Inténtalo de nuevo en unos minutos."
CANNOT_CHECK_STOCK = "No pude consultar el stock ahora mismo. Inténtalo de nuevo en unos minutos."
NEEDS_ID = "Dime el número del ticket (por ejemplo, NXV-000054) para consultar su estado."
READ_ONLY = "Solo puedo consultar tickets e inventario: no puedo crearlos, cambiarlos ni borrarlos. No se ha modificado nada."
NO_SUCH_PRODUCT = "No encontré ese producto en el gestor de inventario, así que no puedo decirte su stock."


def _line(ticket: dict) -> str:
    return (f"Ticket {ticket['id']}: {STATUS.get(ticket['status'], ticket['status'])}. Categoría: {CATEGORY.get(ticket['category'], ticket['category'])}. "
            f"Origen: {ORIGIN.get(ticket['origin'], ticket['origin'])} ({ticket['branch']}). Creado el {ticket['created_at'][:10]}, "
            f"actualizado el {ticket['updated_at'][:10]}. Asunto: {ticket['title']}")


def _missing(ids: list[str]) -> str:
    return f"No encontré {'el ticket' if len(ids) == 1 else 'los tickets'} {', '.join(ids)} en el gestor de incidentes, así que no puedo decirte su estado."


def tickets_found(result: dict, request: dict) -> str:
    lines = [_line(ticket) for ticket in result["tickets"]]
    if not request.get("ticket_ids"):
        shown = f"; los {len(lines)} más recientes" if result["total"] > len(lines) else ""
        found = "1 ticket que coincide" if result["total"] == 1 else f"{result['total']} tickets que coinciden"
        lines.insert(0, f"Según el gestor de incidentes, hay {found}{shown}:")
    if result.get("missing"):
        lines.append(_missing(result["missing"]))
    return "\n".join(lines)


def ticket_fallback(result: dict, request: dict) -> str:
    if result["outcome"] == "needs_id":
        return NEEDS_ID
    if result["outcome"] == "no_client":
        return NO_CLIENT
    if result["outcome"] == "not_found":
        return _missing(result["missing"]) if result.get("missing") else "El gestor de incidentes no tiene ningún ticket con esas condiciones."
    return CANNOT_CONFIRM_TICKET


def inventory_found(result: dict) -> str:
    lines = [f"- {p['name']} ({p['sku']}, {p['office']}): {p['current_stock']} en stock (mínimo {p['minimum_stock']})" for p in result["products"]]
    return "\n".join(["Según el gestor de inventario:", *lines])


def inventory_fallback(result: dict) -> str:
    return NO_SUCH_PRODUCT if result["outcome"] == "not_found" else CANNOT_CHECK_STOCK
