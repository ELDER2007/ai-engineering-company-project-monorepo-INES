"""The graph of the support agent (``services/api/support_agent``): its routes, what compiling refuses and the trace of each run.

No real model and no Qdrant: ``retrieve()`` and the call to the generation model of the RAG are replaced.
"""

from __future__ import annotations

import json
import stat
import sys
from pathlib import Path

import pytest

sys.path.append(str(Path(__file__).resolve().parents[2] / "services" / "api"))  # where the agent lives; appended, so it never hides anything

from data.pipelines import rag as pipeline  # noqa: E402
from support_agent import graph as agent_graph  # noqa: E402
from support_agent import nodes, trace  # noqa: E402
from support_agent.state import FIELD_TYPES, AgentState  # noqa: E402

FRAGMENT = {"company": "nexova", "source_document": "pricing-model", "section": "Formación corporativa", "language": "es", "chunk_index": 2, "text": "Texto ficticio."}


@pytest.fixture
def rag(monkeypatch):
    """The RAG replaced: what it was asked, and what it answers (change ``found`` to change what the search finds)."""
    made = {"found": [FRAGMENT], "searches": [], "generations": []}

    def retrieve(query, *, k=5, min_score):
        made["searches"].append((query, min_score))
        return made["found"]

    def generate_answer(question, context):
        made["generations"].append((question, context))
        return "SALIDA DEL MODELO"

    def never(question):
        raise AssertionError("query() searches again and hides the steps: the graph must not call it")

    monkeypatch.setattr(pipeline, "retrieve", retrieve)
    monkeypatch.setattr(pipeline, "generate_answer", generate_answer)
    monkeypatch.setattr(pipeline, "query", never)
    monkeypatch.delenv("RAG_MIN_SCORE", raising=False)
    return made


def ran(result: dict) -> list[str]:
    return [step["node"] for step in result["steps"]]


# ---------------------------------------------------------------- the state and the routes


def test_the_state_is_only_what_a_node_needs_and_keeps_no_history():
    assert set(AgentState.__annotations__) == {"question", "sources", "requests", "reasons", "tickets", "inventory", "context", "answer", "error",
                                               "user", "staff", "memories", "pending", "decision", "proposal", "client", "verdict", "guard"}
    assert FIELD_TYPES == {"question": str, "sources": list, "requests": dict, "reasons": list, "tickets": dict, "inventory": dict, "context": list, "answer": str, "error": str,
                           "user": str, "staff": bool, "memories": list, "pending": dict, "decision": dict, "proposal": dict, "client": str, "verdict": str, "guard": list}


def test_a_question_with_context_goes_through_retrieve_and_generation_separately(rag, tmp_path):
    result = trace.run_agent("  ¿Pregunta ficticia?  ", folder=tmp_path)
    assert ran(result) == ["receive_question", "choose_sources", "retrieve", "generate_answer"]
    assert result["status"] == "answered" and result["answer"] == "SALIDA DEL MODELO"
    assert rag["searches"] == [("¿Pregunta ficticia?", pipeline.MIN_SCORE)]  # trimmed, searched ONCE, with the threshold of the RAG
    assert rag["generations"] == [("¿Pregunta ficticia?", [FRAGMENT])]  # the context retrieve produced


@pytest.mark.parametrize("question", ["", "   \n\t "])
def test_an_empty_question_ends_with_a_clear_error_without_searching(rag, tmp_path, question):
    result = trace.run_agent(question, folder=tmp_path)
    assert ran(result) == ["receive_question"] and result["status"] == "rejected"
    assert result["error"] == nodes.EMPTY_QUESTION and result["answer"] is None
    assert rag["searches"] == [] and rag["generations"] == []


def test_with_nothing_above_the_threshold_it_says_so_and_calls_no_model(rag, tmp_path):
    rag["found"] = []
    result = trace.run_agent("¿Pregunta ficticia?", folder=tmp_path)
    assert ran(result) == ["receive_question", "choose_sources", "retrieve", "no_information"]
    assert result["status"] == "no_information" and result["answer"] == nodes.NO_INFORMATION and rag["generations"] == []


def test_the_edges_are_conditions_on_the_state():
    assert agent_graph.route_after_question({"question": "q"}) == "search" and agent_graph.route_after_question({"error": "e"}) == "stop"
    assert agent_graph.route_after_retrieval({"context": [FRAGMENT]}) == "answer" and agent_graph.route_after_retrieval({"context": []}) == "nothing_found"
    drawn = {(edge.source, edge.target, edge.conditional) for edge in agent_graph.GRAPH.get_graph().edges}
    assert {("receive_question", "choose_sources", True), ("receive_question", "__end__", True), ("choose_sources", "retrieve", True), ("retrieve", "generate_answer", True), ("retrieve", "no_information", True)} <= drawn


def test_no_node_writes_its_own_search_or_generation():
    source = Path(nodes.__file__).read_text(encoding="utf-8")
    assert "pipeline.retrieve(" in source and "pipeline.generate_answer(" in source
    assert "pipeline.query(" not in source and "qdrant" not in source.lower() and "chat/completions" not in source


# ---------------------------------------------------------------- compiling refuses a badly built graph


def broken(change):
    builder = agent_graph.build_graph()
    change(builder)
    return builder


@pytest.mark.parametrize("change, message", [
    (lambda b: b.add_node("suelto", lambda s: {}), "no edge leads to \\['suelto'\\]|there is no way"),
    (lambda b: (b.add_node("callejon", lambda s: {}), b.add_edge("generate_answer", "callejon")), "no way from \\['callejon'\\]"),
    (lambda b: b.add_edge("generate_answer", "no_existe"), "no_existe"),
    (lambda b: b.add_conditional_edges("no_information", lambda s: "x"), "has to name the nodes"),
])
def test_a_structural_mistake_fails_when_compiling(change, message):
    with pytest.raises(agent_graph.GraphStructureError, match=message):
        agent_graph.compile_graph(broken(change))


def test_a_node_nobody_reaches_is_refused_even_with_a_way_out():
    from langgraph.graph import END

    with pytest.raises(agent_graph.GraphStructureError, match="no edge leads to \\['suelto'\\]"):
        agent_graph.compile_graph(broken(lambda b: (b.add_node("suelto", lambda s: {}), b.add_edge("suelto", END))))


def test_a_node_that_declares_a_field_the_state_does_not_have_fails_when_compiling():
    specs = {**agent_graph.NODES, "retrieve": agent_graph.NodeSpec(nodes.retrieve, frozenset({"contexto"}))}
    with pytest.raises(agent_graph.GraphStructureError, match="'contexto'.*the state does not have"):
        agent_graph.compile_graph(specs=specs)


@pytest.mark.parametrize("returned, message", [({"answer": "x"}, "may only change"), ({"context": "texto"}, "wrong type"), (None, "may only change")])
def test_a_node_that_returns_what_it_must_not_stops_the_run(rag, tmp_path, returned, message):
    specs = {**agent_graph.NODES, "retrieve": agent_graph.NodeSpec(lambda state: returned, frozenset({"context"}))}
    with pytest.raises(trace.AgentRunError):
        trace.run_agent("¿Pregunta ficticia?", specs=specs, folder=tmp_path)
    (saved,) = tmp_path.glob("*.json")
    assert message in json.loads(saved.read_text(encoding="utf-8"))["error"]


# ---------------------------------------------------------------- the trace


def test_the_trace_is_saved_and_says_what_ran_in_order_and_what_each_node_produced(rag, tmp_path):
    result = trace.run_agent("¿Pregunta ficticia?", folder=tmp_path)
    saved = trace.read_trace(result["run_id"], folder=tmp_path)
    assert saved == result and saved["question"] == "¿Pregunta ficticia?" and saved["started_at"]
    assert [step["order"] for step in saved["steps"]] == [1, 2, 3, 4] and all(step["error"] is None and step["seconds"] >= 0 for step in saved["steps"])
    assert saved["steps"][2]["produced"] == {"context": [{"source_document": "pricing-model", "section": "Formación corporativa", "chunk_index": 2, "text": "Texto ficticio."}]}
    assert saved["steps"][3]["produced"] == {"answer": "SALIDA DEL MODELO"}
    path = tmp_path / f"{result['run_id']}.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600 and list(tmp_path.glob("*.tmp")) == []


def test_each_run_has_its_own_trace(rag, tmp_path):
    first, second = (trace.run_agent("¿Pregunta ficticia?", folder=tmp_path) for _ in range(2))
    assert first["run_id"] != second["run_id"] and len(list(tmp_path.glob("*.json"))) == 2


@pytest.mark.parametrize("problem, kept", [
    (pipeline.KnowledgeBaseError("the vector database cannot answer"), "KnowledgeBaseError: the vector database cannot answer"),
    (RuntimeError("detalle interno con clave-secreta"), "RuntimeError"),
])
def test_a_node_that_fails_leaves_a_trace_with_where_and_why_and_no_internal_detail(rag, tmp_path, monkeypatch, problem, kept):
    def fails(question, context):
        raise problem

    monkeypatch.setattr(pipeline, "generate_answer", fails)
    with pytest.raises(trace.AgentRunError) as failure:
        trace.run_agent("¿Pregunta ficticia?", folder=tmp_path)
    saved = trace.read_trace(failure.value.run_id, folder=tmp_path)
    assert failure.value.node == "generate_answer" and saved["status"] == "failed" and saved["answer"] is None
    assert ran(saved) == ["receive_question", "choose_sources", "retrieve", "generate_answer"] and saved["steps"][-1]["error"] == saved["error"] == kept
    assert "clave-secreta" not in json.dumps(saved) and "clave-secreta" not in str(failure.value)


@pytest.mark.parametrize("run_id", ["../../etc/passwd", "abc", "Z" * 32])
def test_only_a_run_id_can_be_read(tmp_path, run_id):
    with pytest.raises(ValueError):
        trace.read_trace(run_id, folder=tmp_path)


def test_where_the_traces_go(monkeypatch, tmp_path):
    monkeypatch.delenv("AGENT_TRACE_DIR", raising=False)
    monkeypatch.delenv("DATA_DIR", raising=False)
    assert trace.trace_folder() == Path(trace.__file__).resolve().parent / "traces"
    monkeypatch.setenv("DATA_DIR", str(tmp_path))
    assert trace.trace_folder() == tmp_path / "agent" / "traces"
    monkeypatch.setenv("AGENT_TRACE_DIR", str(tmp_path / "t"))
    assert trace.trace_folder() == tmp_path / "t"
    assert "services/api/support_agent/traces/" in (Path(__file__).resolve().parents[2] / ".gitignore").read_text(encoding="utf-8")


def test_the_command_line_runs_and_shows_a_trace(rag, tmp_path, monkeypatch, capsys):
    from support_agent.__main__ import main

    monkeypatch.setenv("AGENT_TRACE_DIR", str(tmp_path))
    assert main(["¿Pregunta ficticia?"]) == 0
    out, err = capsys.readouterr()
    assert out == "SALIDA DEL MODELO\n" and "receive_question -> choose_sources -> retrieve -> generate_answer" in err
    run_id = next(tmp_path.glob("*.json")).stem
    assert main(["--show", run_id]) == 0 and json.loads(capsys.readouterr().out)["run_id"] == run_id
    assert main(["--show", "0" * 32]) == 1
    assert main(["--checkpoints", run_id]) == 0 and [item["next"] for item in json.loads(capsys.readouterr().out)][-1] == []
    assert main(["--resume", run_id]) == 1 and "nothing left to do" in capsys.readouterr().err


# ---------------------------------------------------------------- checkpoints: inspect and resume


def test_the_state_is_saved_after_every_step_and_can_be_inspected_later(rag, tmp_path):
    result = trace.run_agent("  ¿Pregunta ficticia?  ", folder=tmp_path)
    saved = trace.checkpoints(result["run_id"], folder=tmp_path)  # read back from disk
    assert [item["next"] for item in saved] == [["__start__"], ["receive_question"], ["choose_sources"], ["retrieve"], ["generate_answer"], []]
    assert saved[1]["state"] == {"question": "  ¿Pregunta ficticia?  "} and saved[2]["state"] == {"question": "¿Pregunta ficticia?"}
    assert saved[4]["state"]["context"][0]["source_document"] == "pricing-model" and "answer" not in saved[4]["state"]
    assert saved[5]["state"]["answer"] == "SALIDA DEL MODELO" and all(item["saved_at"] for item in saved)
    assert stat.S_IMODE((tmp_path / trace.CHECKPOINTS_FILE).stat().st_mode) == 0o600
    assert len(rag["searches"]) == 1  # looking does not run anything


def test_a_failed_run_is_resumed_from_where_it_stopped(rag, tmp_path, monkeypatch):
    def down(question, context):
        raise pipeline.KnowledgeBaseError("the model API answered HTTP 429")

    working = pipeline.generate_answer
    monkeypatch.setattr(pipeline, "generate_answer", down)
    with pytest.raises(trace.AgentRunError) as failure:
        trace.run_agent("¿Pregunta ficticia?", folder=tmp_path)
    run_id = failure.value.run_id
    assert trace.checkpoints(run_id, folder=tmp_path)[-1]["next"] == ["generate_answer"]
    monkeypatch.setattr(pipeline, "generate_answer", working)
    result = trace.resume_agent(run_id, folder=tmp_path)
    assert result["status"] == "answered" and result["answer"] == "SALIDA DEL MODELO" and result["error"] is None and result["run_id"] == run_id
    assert len(rag["searches"]) == 1 and rag["generations"] == [("¿Pregunta ficticia?", [FRAGMENT])]  # retrieve was NOT repeated
    assert ran(result) == ["receive_question", "choose_sources", "retrieve", "generate_answer", "generate_answer"] and result["steps"][3]["error"] and len(result["resumed_at"]) == 1
    assert trace.read_trace(run_id, folder=tmp_path) == result
    with pytest.raises(ValueError, match="nothing left to do"):
        trace.resume_agent(run_id, folder=tmp_path)


def test_a_run_that_fails_again_keeps_saying_so(rag, tmp_path, monkeypatch):
    def down(question, context):
        raise pipeline.KnowledgeBaseError("still down")

    monkeypatch.setattr(pipeline, "generate_answer", down)
    with pytest.raises(trace.AgentRunError) as failure:
        trace.run_agent("¿Pregunta ficticia?", folder=tmp_path)
    with pytest.raises(trace.AgentRunError):
        trace.resume_agent(failure.value.run_id, folder=tmp_path)
    saved = trace.read_trace(failure.value.run_id, folder=tmp_path)
    assert saved["status"] == "failed" and ran(saved)[-2:] == ["generate_answer", "generate_answer"] and saved["steps"][-1]["error"].endswith("still down")


@pytest.mark.parametrize("what", [trace.checkpoints, trace.resume_agent])
def test_an_unknown_run_is_an_error(tmp_path, what):
    with pytest.raises((ValueError, OSError)):
        what("0" * 32, folder=tmp_path)
    with pytest.raises(ValueError, match="32 hexadecimal"):
        what("../otro", folder=tmp_path)


# ---------------------------------------------------------------- with the real retrieve() and generate_answer()


def test_the_graph_works_with_the_real_functions_of_the_rag(tmp_path, monkeypatch):
    """The real documents, retrieve() and generate_answer(), Qdrant in memory. Only the two models are made up."""
    from qdrant_client import QdrantClient

    from data.process import rag

    database, asked = QdrantClient(":memory:"), []

    def vector(text, model):
        return [1.0, 0.0] if "8 semanas" in text else [0.0, 1.0] if "capital" in text else [0.7, -0.7]

    def completion(system, message, model):
        asked.append(message)
        return "RESPUESTA DEL MODELO FICTICIO"

    monkeypatch.setenv("EMBEDDING_MODEL_ID", "fictitious-embedding")
    monkeypatch.setenv("GENERATION_MODEL_ID", "fictitious-chat")
    monkeypatch.setenv("RAG_MIN_SCORE", "0.5")
    monkeypatch.setattr(rag, "_request_embedding", vector)
    monkeypatch.setattr(pipeline, "_request_completion", completion)
    monkeypatch.setattr(rag, "qdrant_client_from_settings", lambda: database)
    assert rag.setup(client=database) == 13

    found = trace.run_agent("¿Cuánto cuesta un programa de formación de 8 semanas?", folder=tmp_path)
    assert found["status"] == "answered" and ran(found) == ["receive_question", "choose_sources", "retrieve", "generate_answer"]
    fragments = found["steps"][2]["produced"]["context"]
    assert 0 < len(fragments) <= 5 and all(item["source_document"] and item["section"] and item["text"] for item in fragments)
    assert len(asked) == 1 and all(item["text"] in asked[0] for item in fragments)  # the model got exactly what retrieve found

    nothing = trace.run_agent("¿Cuál es la capital de Australia?", folder=tmp_path)
    assert nothing["status"] == "no_information" and len(asked) == 1  # no model was called
