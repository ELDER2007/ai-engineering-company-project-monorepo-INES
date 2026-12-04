"""The tools of the support agent (live data) and how the graph routes to them.

The tools run against the REAL service layers of the incident and inventory managers, over throw-away data (a temporary TinyDB file and a temporary
SQLite database): never the data of the repository, never a real database. The models of the RAG are replaced.
"""

from __future__ import annotations

import ast
import sys
import time
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parents[2] / "services" / "api"))

from data.pipelines import rag as pipeline  # noqa: E402
from support_agent import messages, routing, trace  # noqa: E402
from support_agent.tools import inventory, tickets  # noqa: E402
from support_agent.tools.contracts import InventoryQuery, Ticket, TicketQuery  # noqa: E402


@pytest.fixture(autouse=True)
def throw_away(tmp_path, monkeypatch):
    """No real database can be reached, even by the settings file the API loads when it is first imported (a variable that is set wins)."""
    for name in ("DATABASE_URL", "TELEMETRY_DATABASE_URL", "REPORTING_DATABASE_URL"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("DATA_DIR", str(tmp_path / "data"))
    monkeypatch.setenv("AGENT_TRACE_DIR", str(tmp_path / "traces"))


@pytest.fixture
def incidents(monkeypatch, tmp_path):
    """The real incident manager over a temporary file, with three tickets created through its own service."""
    from incidents import incident_schemas as schemas
    from incidents import incident_service as service
    from incidents import incident_store as store

    monkeypatch.setattr(store, "_db", None)
    made = []
    for title, category in (("No puedo entrar", "ACCESS"), ("Factura duplicada", "BILLING"), ("Cobro erróneo", "BILLING")):
        payload = schemas.IncidentCreate(title=title, description="Descripción privada del cliente", category=category, origin="internal", branch="Valencia")
        made.append(service.create_incident(payload, actor="agente@example.com").id)
    yield {"ids": made, "service": service, "schemas": schemas, "file": tmp_path / "data" / "incidents" / "db.json"}
    store._db = None


@pytest.fixture
def stock(monkeypatch, tmp_path):
    """The real inventory manager over a temporary SQLite database, with two products and an inbound order."""
    from sqlmodel import Session, SQLModel

    from inventory import database, schemas, service

    engine = database.build_engine(f"sqlite:///{tmp_path / 'inventory.sqlite'}")
    SQLModel.metadata.create_all(engine)
    monkeypatch.setattr(database, "get_engine", lambda: engine)
    with Session(engine) as session:
        laptop = service.create_asset(session, schemas.AssetCreate(name="Portátil de pruebas", sku="NXV-IT-900", category="hardware", office="Miami", minimum_stock=2))
        service.create_asset(session, schemas.AssetCreate(name="Resma de papel", sku="NXV-OFF-900", category="office_supplies", office="Valencia", minimum_stock=0))
        service.register_inbound(session, schemas.AssetEntryCreate(asset_id=laptop.id, quantity=7, office="Miami", supplier="Proveedor ficticio"), user_uuid="u")
    yield engine
    engine.dispose()


def ran(result):
    return [step["node"] for step in result["steps"]]


@pytest.fixture
def rag(monkeypatch):
    asked = []
    monkeypatch.setattr(pipeline, "retrieve", lambda query, *, k=5, min_score: asked.append(query) or [{"source_document": "pricing-model", "section": "s", "chunk_index": 0, "text": "t"}])
    monkeypatch.setattr(pipeline, "generate_answer", lambda question, context: "RESPUESTA DE LA BASE")
    monkeypatch.delenv("RAG_MIN_SCORE", raising=False)
    return asked


# ================================================================ routing: the agent decides, nobody says which source


@pytest.mark.parametrize("question, sources, request_of_tickets", [
    ("¿En qué estado está el ticket 482?", ["tickets"], {"ticket_ids": ["NXV-000482"]}),
    ("estado de la incidencia nxv-000054", ["tickets"], {"ticket_ids": ["NXV-000054"]}),
    ("¿Cómo va el caso #7?", ["tickets"], {"ticket_ids": ["NXV-000007"]}),
    ("¿Cuántos tickets abiertos de facturación hay?", ["tickets"], {"statuses": ["open"], "categories": ["BILLING"], "search": True}),
    ("¿Qué pasa con mi incidencia?", ["tickets"], {"statuses": [], "categories": [], "search": False}),
    ("¿Tenemos stock de portátiles en Miami?", ["inventory"], None),
    ("Estado del ticket 54 y ¿cuál es la garantía de reemplazo?", ["tickets", "rag"], {"ticket_ids": ["NXV-000054"]}),
    ("¿Hay stock de portátiles y cuánto cuesta un programa de formación?", ["inventory", "rag"], None),
    ("¿Cuánto cuesta un programa de formación de 8 semanas?", ["rag"], None),
    ("¿Qué pasa si el candidato se va a los 4 meses?", ["rag"], None),
    ("El cliente pide bajar la tarifa del 22 % al 15 %. ¿Se la puedo ofrecer?", ["rag"], None),
    ("¿Cuál es el procedimiento si hay una incidencia?", ["rag"], None),
    ("En caso de descuento, ¿quién decide?", ["rag"], None),
    # ways of asking the first rules missed
    ("¿Cuántos casos abiertos hay?", ["tickets"], {"statuses": ["open"], "categories": [], "search": True}),
    ("¿Cuántas quejas siguen abiertas?", ["tickets"], None),
    ("¿Qué incidencias tenemos pendientes?", ["tickets"], {"statuses": ["open", "in_progress"], "categories": [], "search": True}),
    ("¿Tenemos incidencias en curso?", ["tickets"], None),
    ("¿Cuántos portátiles tenemos?", ["inventory"], None),
    ("¿Hay impresoras disponibles?", ["inventory"], None),
    ("¿Disponemos de algún teclado?", ["inventory"], None),
    ("¿Qué pasa si hay una incidencia con la factura de un cliente nuevo?", ["rag"], None),
    ("¿Hay casos de empresas del mismo sector?", ["rag"], None),
    ("¿Hay material de formación incluido en el programa?", ["rag"], None),
    ("¿Cuántas semanas dura cada curso?", ["rag"], None),
    ("¿Cuántos programas de formación hay?", ["rag"], None),
    ("¿Tenemos oficina en Miami?", ["rag"], None),
])
def test_the_question_alone_decides_the_sources(question, sources, request_of_tickets):
    chosen, requests, reasons = routing.plan(question)
    assert chosen == sources and reasons
    if request_of_tickets is not None:
        assert requests["tickets"] == request_of_tickets


# ================================================================ the ticket tool: real service, typed, read only


def test_it_reads_a_ticket_with_the_fields_of_the_contract_and_nothing_private(incidents):
    result = tickets.lookup_tickets(TicketQuery(ticket_ids=[incidents["ids"][0]]))
    (found,) = result.tickets
    assert result.outcome == "found" and (found.id, found.status, found.category, found.branch) == (incidents["ids"][0], "open", "ACCESS", "Valencia")
    assert set(Ticket.model_fields) == {"id", "title", "category", "status", "origin", "branch", "created_at", "updated_at"}
    assert "Descripción privada" not in result.model_dump_json()


def test_it_gives_the_state_the_service_has_now(incidents):
    ticket_id = incidents["ids"][0]
    assert tickets.lookup_tickets(TicketQuery(ticket_ids=[ticket_id])).tickets[0].status == "open"
    incidents["service"].change_status(ticket_id, incidents["schemas"].StatusChange(status="in_progress"), actor="agente@example.com")
    assert tickets.lookup_tickets(TicketQuery(ticket_ids=[ticket_id])).tickets[0].status == "in_progress"  # nothing was copied or cached


def test_it_searches_by_status_and_category_and_says_how_many(incidents):
    result = tickets.lookup_tickets(TicketQuery(statuses=["open"], categories=["BILLING"], limit=1))
    assert result.outcome == "found" and result.total == 2 and len(result.tickets) == 1 and result.tickets[0].category == "BILLING"
    assert tickets.lookup_tickets(TicketQuery(statuses=["resolved"])).outcome == "not_found"


def test_a_ticket_that_does_not_exist_and_a_question_without_a_number(incidents):
    missing = tickets.lookup_tickets(TicketQuery(ticket_ids=["NXV-000482"]))
    assert missing.outcome == "not_found" and missing.missing == ["NXV-000482"] and missing.tickets == []
    assert tickets.lookup_tickets(TicketQuery()).outcome == "needs_id"


def test_looking_changes_nothing(incidents, stock):
    before = incidents["file"].read_bytes()
    tickets.lookup_tickets(TicketQuery(ticket_ids=incidents["ids"]))
    tickets.lookup_tickets(TicketQuery(search=True))
    assert incidents["file"].read_bytes() == before
    for module in (tickets, inventory):
        called = {node.func.attr for node in ast.walk(ast.parse(Path(module.__file__).read_text(encoding="utf-8"))) if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)}
        writes = {name for name in called if name.startswith(("create", "update", "change", "register", "insert", "delete", "truncate", "commit"))}
        assert not writes, writes


@pytest.mark.parametrize("module, call", [
    (tickets, lambda: tickets.lookup_tickets(TicketQuery(search=True), timeout=0.05)),
    (inventory, lambda: inventory.lookup_stock(InventoryQuery(), timeout=0.05)),
])
def test_a_service_that_does_not_answer_in_time_is_a_timeout_not_a_hang(monkeypatch, module, call):
    monkeypatch.setattr(module, "_read", lambda query: time.sleep(2))
    start = time.monotonic()
    assert call().outcome == "timeout" and time.monotonic() - start < 1


def test_the_timeouts_are_explicit_numbers():
    assert tickets.TICKET_TIMEOUT_SECONDS == 3.0 and inventory.INVENTORY_TIMEOUT_SECONDS == 5.0


def test_a_damaged_service_is_unavailable_not_an_error(incidents, monkeypatch):
    from incidents import incident_store as store

    incidents["file"].write_text("esto no es JSON", encoding="utf-8")
    monkeypatch.setattr(store, "_db", None)
    assert tickets.lookup_tickets(TicketQuery(search=True)).outcome == "unavailable"


# ================================================================ the inventory tool


def test_it_reads_the_stock_computed_by_the_inventory(stock):
    result = inventory.lookup_stock(InventoryQuery(terms=["portatiles"], office="Miami"))
    (product,) = result.products
    assert result.outcome == "found" and (product.sku, product.current_stock, product.minimum_stock) == ("NXV-IT-900", 7, 2)
    assert [p.sku for p in inventory.lookup_stock(InventoryQuery(terms=["resmas", "papel"])).products] == ["NXV-OFF-900"]
    assert len(inventory.lookup_stock(InventoryQuery()).products) == 2


def test_a_product_it_does_not_have_and_an_inventory_that_fails(stock, monkeypatch):
    from inventory import database

    assert inventory.lookup_stock(InventoryQuery(terms=["impresora"])).outcome == "not_found"
    assert inventory.lookup_stock(InventoryQuery(terms=["portatil"], office="Valencia")).outcome == "not_found"
    monkeypatch.setattr(database, "get_engine", lambda: (_ for _ in ()).throw(RuntimeError("sin base")))
    assert inventory.lookup_stock(InventoryQuery()).outcome == "unavailable"


# ================================================================ the graph with the tools


def test_a_ticket_question_uses_the_tool_and_not_the_rag(incidents, rag):
    result = trace.run_agent(f"¿En qué estado está el ticket {incidents['ids'][1]}?")
    assert ran(result) == ["receive_question", "choose_sources", "lookup_tickets", "compose_answer"] and rag == []
    assert result["sources_used"] == ["tickets"] and result["status"] == "answered"
    assert result["answer"].startswith(f"Ticket {incidents['ids'][1]}: abierto.") and "Factura duplicada" in result["answer"]


def test_a_stock_question_uses_the_inventory_only(stock, rag):
    result = trace.run_agent("¿Tenemos stock de portátiles?")
    assert ran(result) == ["receive_question", "choose_sources", "lookup_inventory", "compose_answer"] and rag == [] and result["sources_used"] == ["inventory"]
    assert "7 en stock" in result["answer"]


def test_a_question_that_needs_both_says_both_in_order(incidents, rag):
    result = trace.run_agent(f"Estado del ticket {incidents['ids'][0]} y ¿cuál es la garantía de reemplazo?")
    assert ran(result) == ["receive_question", "choose_sources", "lookup_tickets", "retrieve", "generate_answer", "compose_answer"]
    assert result["sources_used"] == ["tickets", "rag"]
    assert result["answer"].index("Ticket NXV-") < result["answer"].index("RESPUESTA DE LA BASE")


def test_all_three_sources(incidents, stock, rag):
    result = trace.run_agent(f"Estado del ticket {incidents['ids'][0]}, stock de portátiles y precio de la formación")
    assert result["sources_used"] == ["tickets", "inventory", "rag"]
    assert ran(result)[-4:] == ["lookup_inventory", "retrieve", "generate_answer", "compose_answer"]


@pytest.mark.parametrize("outcome, expected", [
    ("timeout", messages.CANNOT_CONFIRM_TICKET), ("unavailable", messages.CANNOT_CONFIRM_TICKET),
])
def test_when_the_ticket_tool_fails_the_graph_takes_the_fallback_and_invents_nothing(monkeypatch, rag, outcome, expected):
    from support_agent.tools.contracts import TicketResult

    monkeypatch.setattr(tickets, "lookup_tickets", lambda query: TicketResult(outcome=outcome))
    result = trace.run_agent("¿En qué estado está el ticket 54?")
    assert ran(result) == ["receive_question", "choose_sources", "lookup_tickets", "ticket_fallback", "compose_answer"]
    assert result["status"] == "fallback" and result["answer"] == expected and rag == []
    assert not any(word in result["answer"] for word in messages.STATUS.values())


def test_a_ticket_that_does_not_exist_goes_to_the_fallback(incidents, rag):
    result = trace.run_agent("¿En qué estado está el ticket 482?")
    assert "ticket_fallback" in ran(result) and result["status"] == "fallback"
    assert result["answer"] == "No encontré el ticket NXV-000482 en el gestor de incidentes, así que no puedo decirte su estado."


def test_the_fallback_of_a_tool_does_not_stop_the_other_sources(monkeypatch, rag):
    from support_agent.tools.contracts import TicketResult

    monkeypatch.setattr(tickets, "lookup_tickets", lambda query: TicketResult(outcome="timeout"))
    result = trace.run_agent("Estado del ticket 54 y ¿cuál es la garantía de reemplazo?")
    assert ran(result)[-4:] == ["ticket_fallback", "retrieve", "generate_answer", "compose_answer"] and result["status"] == "answered"
    assert result["answer"] == f"{messages.CANNOT_CONFIRM_TICKET}\n\nRESPUESTA DE LA BASE"


@pytest.mark.parametrize("question, change", [
    ("Cierra el ticket NXV-000054", True), ("Borra el ticket 54", True), ("¿Puedes cerrar el ticket 3?", True), ("Por favor actualiza la incidencia 9", True),
    ("Necesito cambiar el estado del ticket 5", True), ("Crea un ticket nuevo", True), ("El ticket 4 ya está arreglado, ciérralo", True), ("Añade stock de resmas al inventario", True),
    ("¿Se ha cerrado ya el ticket NXV-000012?", False), ("¿Está resuelto el ticket 30?", False), ("¿Cuántos tickets cerrados hay?", False), ("¿Cuántas incidencias abiertas hay?", False),
    ("¿En qué estado está el ticket 482?", False), ("¿Cuándo se actualizó el ticket 7?", False), ("¿Tenemos stock de portátiles?", False), ("¿Podemos cambiar el esquema de pago?", False),
])
def test_asking_for_a_change_is_told_apart_from_asking_about_it(question, change):
    assert routing.plan(question)[1].get("change_requested", False) is change


def test_a_request_to_change_a_ticket_is_answered_that_it_can_only_read(incidents, rag):
    before = incidents["file"].read_bytes()
    result = trace.run_agent(f"Cierra el ticket {incidents['ids'][0]}")
    assert result["answer"].startswith(messages.READ_ONLY) and f"Ticket {incidents['ids'][0]}: abierto." in result["answer"]
    assert incidents["file"].read_bytes() == before
    assert trace.run_agent("Crea un ticket nuevo")["answer"] == messages.READ_ONLY  # no number is asked for


def test_one_match_is_said_in_singular():
    ticket = {"id": "NXV-000001", "title": "t", "category": "ACCESS", "status": "open", "origin": "internal", "branch": "b", "created_at": "2026-01-01", "updated_at": "2026-01-01"}
    assert "hay 1 ticket que coincide:" in messages.tickets_found({"tickets": [ticket], "total": 1, "missing": []}, {})


def test_the_model_is_told_the_live_part_is_already_answered_only_when_a_tool_was_used(incidents, rag, monkeypatch):
    """Found with the real model: under the state of the ticket it wrote that it had no information about the ticket."""
    asked = []
    monkeypatch.setattr(pipeline, "generate_answer", lambda question, context: asked.append(question) or "x")
    trace.run_agent("¿Cuál es la garantía de reemplazo?")
    question = f"Estado del ticket {incidents['ids'][0]} y ¿cuál es la garantía de reemplazo?"
    trace.run_agent(question)
    assert asked[0] == "¿Cuál es la garantía de reemplazo?"  # knowledge only: exactly as typed
    assert asked[1].startswith(question + "\n\n(") and "tickets o incidencias" in asked[1] and "stock" not in asked[1]
    assert rag[-1] == question  # the search uses the question as it was asked

