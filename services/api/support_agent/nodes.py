"""The nodes of the graph. Each one does one thing and returns only the fields of the state it changes."""

from __future__ import annotations

from data.pipelines import rag as pipeline

from .state import AgentState

EMPTY_QUESTION = "La pregunta está vacía: escribe qué quieres saber."
NO_INFORMATION = "No tengo información sobre eso en la base de conocimiento de Nexova."


def receive_question(state: AgentState) -> AgentState:
    """Take the question in: trimmed, or an error if there is none."""
    question = state.get("question")
    if not isinstance(question, str) or not question.strip():
        return {"error": EMPTY_QUESTION}
    return {"question": question.strip()}


def retrieve(state: AgentState) -> AgentState:
    """Search the knowledge base with the ``retrieve()`` of the RAG, with the same minimum similarity ``query()`` uses."""
    return {"context": pipeline.retrieve(state["question"], min_score=pipeline.min_score_setting())}


def generate_answer(state: AgentState) -> AgentState:
    """Let the model write the answer from the context ``retrieve`` already produced. It searches for nothing."""
    return {"answer": pipeline.generate_answer(state["question"], state["context"])}


def no_information(state: AgentState) -> AgentState:
    """Nothing in the knowledge base is close enough: say so. No model is called, so nothing can be made up over an empty context."""
    return {"answer": NO_INFORMATION}
