"""The `rfp_intake` graph (LangGraph), dedicated to the RFPs and separate from any other agent graph.

    convert -> classify -> (not an RFP: end)
                        -> extract -> orchestrate -> one worker per department, in parallel -> synthesize -> end

The graph does not touch the database: it returns its state and `interface.py` persists it.
"""

import operator
from typing import Annotated, TypedDict

from langgraph.graph import END, START, StateGraph
from langgraph.types import Send

from data.pipelines.rfp_intake import agents, handoff
from data.pipelines.rfp_intake.convert import pdf_to_markdown
from data.pipelines.rfp_intake.metrics import readability_metrics


class IntakeState(TypedDict, total=False):
    pdf_path: str
    markdown: str
    readability: dict
    # A person says this is an RFP: the classifier's earlier "no" is not asked again.
    confirmed_rfp: bool
    classification: agents.Classification
    metadata: agents.Metadata
    plan: list[agents.Assignment]
    not_covered: list[str]
    # The parallel workers each append one item.
    results: Annotated[list[tuple[str, agents.KeyAspects]], operator.add]
    sections: dict[str, agents.KeyAspects]
    overview: str
    workstreams: list[handoff.Workstream]
    sales_requests: list[handoff.SalesRequest]


def build_graph(model: agents.Model):
    def convert(state: IntakeState) -> IntakeState:
        markdown = pdf_to_markdown(state["pdf_path"])
        return {"markdown": markdown, "readability": readability_metrics(markdown)}

    def classify(state: IntakeState) -> IntakeState:
        if state.get("confirmed_rfp"):
            return {"classification": agents.Classification(is_rfp=True, reason="Confirmada como RFP por una persona del equipo.")}
        return {"classification": agents.classify(model, state["markdown"])}

    def after_classify(state: IntakeState) -> str:
        return "extract" if state["classification"].is_rfp else END

    def extract(state: IntakeState) -> IntakeState:
        return {"metadata": agents.extract_metadata(model, state["markdown"])}

    def orchestrate(state: IntakeState) -> IntakeState:
        plan = agents.plan_departments(model, state["markdown"], state["metadata"])
        return {"plan": plan.departments, "not_covered": plan.not_covered}

    def fan_out(state: IntakeState) -> list[Send]:
        return [
            Send("worker", {"markdown": state["markdown"], "metadata": state["metadata"], "assignment": assignment})
            for assignment in state["plan"]
        ]

    def worker(task: dict) -> IntakeState:
        assignment = task["assignment"]
        aspects = agents.analyse_department(model, task["markdown"], task["metadata"], assignment)
        return {"results": [(assignment.department_id, aspects)]}

    def synthesize(state: IntakeState) -> IntakeState:
        found = dict(state["results"])
        # In the order of the plan, whatever order the workers finished in.
        sections = {a.department_id: found[a.department_id] for a in state["plan"]}
        overview = agents.write_overview(model, state["markdown"], state["metadata"], sections)
        workstreams = handoff.workstreams(state["plan"], sections)
        requests = handoff.sales_requests(workstreams)
        return {"sections": sections, "overview": overview, "workstreams": workstreams, "sales_requests": requests}

    graph = StateGraph(IntakeState)
    graph.add_node("convert", convert)
    graph.add_node("classify", classify)
    graph.add_node("extract", extract)
    graph.add_node("orchestrate", orchestrate)
    graph.add_node("worker", worker)
    graph.add_node("synthesize", synthesize)
    graph.add_edge(START, "convert")
    graph.add_edge("convert", "classify")
    graph.add_conditional_edges("classify", after_classify, ["extract", END])
    graph.add_edge("extract", "orchestrate")
    graph.add_conditional_edges("orchestrate", fan_out, ["worker"])
    graph.add_edge("worker", "synthesize")
    graph.add_edge("synthesize", END)
    return graph.compile(name="rfp_intake")
