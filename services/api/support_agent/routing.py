"""Which sources a question needs: the knowledge base (RAG), the ticket tool, the inventory tool, or several. Nobody has to say it.

Plain rules on the words of the question: they cost nothing, give the same answer every time and say WHY, which goes to the trace. Their limit: a way of
asking they do not foresee goes to the knowledge base, which answers that it has no information.

* A ticket number (``NXV-000054``, ``ticket 482``) or words like ticket or incidencia asking for a state, a count or a list: the ticket tool. A question
  about how to handle incidents (política, procedimiento) is knowledge, not a ticket.
* Words of stock (stock, existencias, inventario, almacén, unidades, quedan): the inventory tool.
* Words of policy or sales (precio, tarifa, garantía, plazo...) next to a tool question: the knowledge base too.
* Anything else: the knowledge base.
"""

from __future__ import annotations

import re
import unicodedata

_TICKET_ID = re.compile(r"\bnxv[-\s]?(\d{1,6})\b")
_TICKET_NUMBER = re.compile(r"\b(?:ticket|tiquet|tique|incidencia|incidente|caso)s?\s*(?:numero|num\.?|n[º°o]\.?|id)?\s*#?\s*(\d{1,6})\b")
_TICKET_WORD = re.compile(r"\b(?:ticket|tiquet|tique|incidencia|incidente)s?\b")
# "casos" or "quejas" are also words of sales talk: they are tickets only together with a state ("casos abiertos", "quejas pendientes")
_TICKET_LIKE = re.compile(r"\b(?:casos?|quejas?|reclamacion(?:es)?)\b")
_PENDING = re.compile(r"\b(?:pendientes?|sin resolver)\b")
_SEARCH = re.compile(r"\b(?:cuant[oa]s?|lista|listame|cuales|muestra|muestrame|ensena|ensename|dame|que (?:tickets|incidencias))\b")
_PROCESS = re.compile(r"\b(?:politica|procedimiento|protocolo|como se|como funciona|que hago|que hacemos si|que pasa si|que ocurre si|en caso de|sla)\b")
_STOCK = re.compile(r"\b(?:stock|existencias|inventario|almacen|unidades|quedan?)\b")
# the kinds of things the inventory manages (equipment and materials): asked together with having or counting them, it is the stock
_EQUIPMENT = re.compile(r"\b(?:portatil(?:es)?|ordenador(?:es)?|raton(?:es)?|teclados?|monitor(?:es)?|hubs?|auricular(?:es)?|impresoras?|webcams?|cables?|resmas?|cuadernos?)\b")
_HAVING = re.compile(r"\b(?:tenemos|teneis|hay|disponemos|disponeis|disponibles?|cuant[oa]s)\b")
_KNOWLEDGE = re.compile(
    r"\b(?:tarifas?|precios?|cuesta[n]?|cuanto vale|descuentos?|garantias?|reemplazo|plazos?|tarda[ns]?|sla|terna|politica|procedimiento|outsourcing|"
    r"headhunting|competencia|programas? de formacion|(?<!en )cursos?)\b")
_FILLER = {"que", "hay", "tenemos", "teneis", "tienen", "cuantos", "cuantas", "cuanto", "cuanta", "disponible", "disponibles", "los", "las", "del", "con", "para", "por",
           "una", "uno", "unos", "unas", "queda", "quedan", "valencia", "miami", "oficina", "sede", "nos", "nuestro", "algun", "alguna", "hola", "saber", "puedes", "decirme"}
_STATUSES = {"open": r"\babiert[oa]s?\b", "in_progress": r"\ben (?:curso|progreso|proceso)\b", "resolved": r"\b(?:resuelt|cerrad)[oa]s?\b", "discarded": r"\bdescartad[oa]s?\b"}
_CATEGORIES = {"TECHNICAL": r"\btecnic[oa]s?\b", "BILLING": r"\b(?:de )?(?:facturacion|cobros?)\b", "ACCESS": r"\b(?:accesos?|contrasenas?)\b",
               "HR_QUERY": r"\b(?:rrhh|recursos humanos|nominas?)\b", "COMPLAINT": r"\b(?:quejas?|reclamacion(?:es)?)\b"}


# a REQUEST to change something: an order ("cierra...") or an asking for it ("puedes cerrar..."). Asking whether something "se ha cerrado" is not one
_ORDERS = r"cierra|cierrame|cierralo|borra|borrame|borralo|elimina|eliminalo|actualiza|cambia|cambiame|cambialo|modifica|crea|creame|abre|abreme|reabre|marca|marcalo|asigna|asignalo|descarta|resuelve|anade|agrega|registra"
_ACTIONS = r"cerrar|borrar|eliminar|actualizar|cambiar|modificar|crear|abrir|reabrir|marcar|asignar|descartar|resolver|anadir|agregar|registrar"
_CHANGE = re.compile(
    rf"(?:^|[.;:,¿!¡]\s*|\b(?:por favor|y|ahora)\s+)(?:{_ORDERS}|{_ACTIONS})(?:lo|la|los|las|me)?\b|"
    rf"\b(?:puedes|podrias|quiero|necesito|hay que|favor de)\s+(?:{_ACTIONS})(?:lo|la|los|las|me)?\b")


def _plain(text: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFKD", text.casefold()) if not unicodedata.combining(c))


def ticket_ids(question: str) -> list[str]:
    plain = _plain(question)
    numbers = _TICKET_ID.findall(plain) + _TICKET_NUMBER.findall(plain)
    return list(dict.fromkeys(f"NXV-{int(number):06d}" for number in numbers))[:5]


def plan(question: str) -> tuple[list[str], dict, list[str]]:
    """``(sources, requests, reasons)``: the sources in the order they are consulted, the input of each tool, and why."""
    plain = _plain(question)
    sources, requests, reasons = [], {}, []
    ids = ticket_ids(question)
    statuses = [name for name, pattern in _STATUSES.items() if re.search(pattern, plain)]
    if _PENDING.search(plain):
        statuses = [name for name in ("open", "in_progress") if name not in statuses] + statuses
    about_tickets = _TICKET_WORD.search(plain) or (_TICKET_LIKE.search(plain) and statuses)
    if ids or (about_tickets and not _PROCESS.search(plain)):
        categories = [name for name, pattern in _CATEGORIES.items() if re.search(pattern, plain)]
        sources.append("tickets")
        requests["tickets"] = {"ticket_ids": ids} if ids else {"statuses": statuses, "categories": categories, "search": bool(_SEARCH.search(plain))}
        reasons.append(f"menciona el ticket {', '.join(ids)}" if ids else "pregunta por tickets o incidencias")
    if _STOCK.search(plain) or (_EQUIPMENT.search(plain) and _HAVING.search(plain)):
        sources.append("inventory")
        office = "Valencia" if "valencia" in plain else "Miami" if "miami" in plain else None
        requests["inventory"] = {"terms": [word for word in re.findall(r"[a-z0-9-]+", plain) if len(word) > 2 and word not in _FILLER and not _STOCK.fullmatch(word)][:20], "office": office}
        reasons.append("pregunta por stock o inventario")
    if sources and _CHANGE.search(plain.strip()):
        requests["change_requested"] = True  # the tools only read: it will be said
        reasons.append("pide un cambio: las herramientas solo consultan")
    knowledge = _KNOWLEDGE.search(plain)
    if not sources:
        sources, reasons = ["rag"], ["no pide datos en vivo: base de conocimiento"]
    elif knowledge:
        sources.append("rag")
        reasons.append(f"además pregunta por «{knowledge.group(0)}», que está en la base de conocimiento")
    return sources, requests, reasons
