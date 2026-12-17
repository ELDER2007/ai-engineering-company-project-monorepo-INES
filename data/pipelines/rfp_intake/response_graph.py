"""The `rfp_response` graph (LangGraph) of part 2: draft and evaluate the section of every active department.

    one node per department (writer_seleccion, writer_capacitacion, writer_soporte), in parallel; inside each one:
        generate (the writer of that department) -> readability | relevance | compliance (in parallel) -> decide -> (passed or out of tries: end)
                                                                                  -> (failed: back to generate with the feedback)

The graph is separate from `rfp_intake` (part 1) and from any other agent graph. It does not touch the database: it returns
its state, and `response_interface.py` persists it. ``progress`` is an optional function called after every draft and every
evaluation, so that the interface can store them while the graph runs.
"""

import operator
from collections.abc import Callable
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from data.pipelines.rfp_intake import draft_handoff, drafting, evaluation
from data.pipelines.rfp_intake.agents import Model
from data.pipelines.rfp_intake.handoff import Handoff
from data.pipelines.rfp_intake.writers import WRITERS, Writer

MAX_ITERATIONS = 3

# progress(event, department_id, payload): event is "drafted" (payload: iteration, draft) or "evaluated" (payload: result).
Progress = Callable[[str, str, dict], None]


class SectionState(TypedDict, total=False):
    context: dict
    iteration: int
    draft: str
    feedback: list[str]
    # Each evaluator appends one criterion result of the current iteration.
    criteria: Annotated[list[tuple[int, evaluation.CriterionResult]], operator.add]
    history: list[evaluation.EvaluationResult]
    result: evaluation.EvaluationResult
    outcome: draft_handoff.SectionOutcome


def build_section_graph(model: Model, writer: Writer, max_iterations: int = MAX_ITERATIONS, progress: Progress | None = None):
    """The generator-evaluator loop of one department, with its own writer."""

    def report(event: str, state: SectionState, payload: dict) -> None:
        if progress:
            progress(event, state["context"]["workstream"]["department_id"], payload)

    def generate(state: SectionState) -> SectionState:
        iteration = state.get("iteration", 0) + 1
        draft = writer.write(model, state["context"], state.get("draft"), state.get("feedback"))
        report("drafted", state, {"iteration": iteration, "draft": draft})
        return {"iteration": iteration, "draft": draft}

    def evaluators(state: SectionState) -> list[Send]:
        payload = {"context": state["context"], "draft": state["draft"], "iteration": state["iteration"]}
        return [Send("readability", payload), Send("relevance", payload), Send("compliance", payload)]

    def readability(task: dict) -> SectionState:
        return {"criteria": [(task["iteration"], evaluation.evaluate_readability(task["draft"]))]}

    def relevance(task: dict) -> SectionState:
        stream = task["context"]["workstream"]
        found = evaluation.evaluate_relevance(model, task["draft"], task["context"], stream["department_id"])
        return {"criteria": [(task["iteration"], found)]}

    def compliance(task: dict) -> SectionState:
        context = task["context"]
        found = evaluation.evaluate_compliance(
            model, task["draft"], context["workstream"]["department_id"], context["currency"], context["metadata"].get("client_name")
        )
        return {"criteria": [(task["iteration"], found)]}

    def decide(state: SectionState) -> SectionState:
        iteration = state["iteration"]
        department_id = state["context"]["workstream"]["department_id"]
        result = evaluation.combine(department_id, iteration, [found for number, found in state["criteria"] if number == iteration])
        history = [*state.get("history", []), result]
        report("evaluated", state, {"iteration": iteration, "result": result})
        update: SectionState = {"result": result, "history": history}
        if result.overall_pass:
            update["outcome"] = _outcome(state, result, history, "passed", stopped_early=False)
        elif not result.fixable or iteration >= max_iterations:
            # Out of tries, or nothing a rewrite could fix: keep the last draft and its evaluation for a person.
            update["outcome"] = _outcome(state, result, history, "needs_human_review", stopped_early=iteration < max_iterations)
        else:
            update["feedback"] = evaluation.feedback(result)
        return update

    def after_decide(state: SectionState) -> str:
        return END if "outcome" in state else "generate"

    graph = StateGraph(SectionState)
    graph.add_node("generate", generate)
    graph.add_node("readability", readability)
    graph.add_node("relevance", relevance)
    graph.add_node("compliance", compliance)
    graph.add_node("decide", decide)
    graph.add_edge(START, "generate")
    graph.add_conditional_edges("generate", evaluators, ["readability", "relevance", "compliance"])
    # `decide` waits for the three evaluators.
    graph.add_edge(["readability", "relevance", "compliance"], "decide")
    graph.add_conditional_edges("decide", after_decide, ["generate", END])
    return graph.compile(name=f"rfp_response_{writer.department_id}")


def _outcome(state: SectionState, result, history, status: str, stopped_early: bool) -> draft_handoff.SectionOutcome:
    stream = state["context"]["workstream"]
    return draft_handoff.SectionOutcome(
        department_id=stream["department_id"],
        department_name=stream["department_name"],
        owner=stream["owner"],
        status=status,
        draft_content=state["draft"],
        evaluation=result,
        iterations=state["iteration"],
        stopped_early=stopped_early,
        history=history,
    )


class ResponseState(TypedDict, total=False):
    handoff: Handoff
    # The branches of the departments each append one outcome.
    outcomes: Annotated[list[draft_handoff.SectionOutcome], operator.add]
    sections: list[draft_handoff.SectionOutcome]


def build_graph(model: Model, max_iterations: int = MAX_ITERATIONS, progress: Progress | None = None):
    def department_node(writer: Writer):
        section_graph = build_section_graph(model, writer, max_iterations, progress)

        def run(task: dict) -> ResponseState:
            return {"outcomes": [section_graph.invoke({"context": task["context"]})["outcome"]]}

        return run

    def fan_out(state: ResponseState) -> list[Send]:
        # Only the departments of the handoff: the others get nothing to write.
        return [
            Send(WRITERS[stream.department_id].name, {"context": drafting.context_for(state["handoff"], stream.department_id)})
            for stream in state["handoff"].workstreams
        ]

    def collect(state: ResponseState) -> ResponseState:
        found = {outcome.department_id: outcome for outcome in state["outcomes"]}
        # In the order of the handoff, whatever order the branches finished in.
        return {"sections": [found[stream.department_id] for stream in state["handoff"].workstreams]}

    graph = StateGraph(ResponseState)
    graph.add_node("collect", collect)
    for writer in WRITERS.values():
        graph.add_node(writer.name, department_node(writer))
        graph.add_edge(writer.name, "collect")
    graph.add_conditional_edges(START, fan_out, [writer.name for writer in WRITERS.values()])
    graph.add_edge("collect", END)
    return graph.compile(name="rfp_response")
