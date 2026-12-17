"""``POST /agent/query``: HTTP access to the graph. It only invokes it: no search, no generation and no routing is written here.

It lives next to ``POST /knowledge/query``, which stays. Same rule as that one: it needs a signed-in user. Nothing of this module is imported by the graph,
so the graph and its tests do not depend on the API.

When a node fails the client gets one generic sentence (never a stack trace nor the reason) and, in the ``X-Agent-Run-Id`` header, the id of the run: the
trace of that id says which node failed and why.

The handler is a plain ``def`` so FastAPI runs the blocking calls in its thread pool.
"""

from __future__ import annotations

import logging
from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException, Query, status

from auth.dependencies import CurrentUser, admin_only, get_current_user
from core.errors import UNAVAILABLE_MESSAGE
from users.schemas import Role

from .guardrails import events
from .schemas import AgentAnswer, AgentQuestion, GuardrailSummary
from .trace import AgentRunError, run_agent

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/agent", tags=["support agent"], dependencies=[Depends(get_current_user)])


@router.post(
    "/query",
    response_model=AgentAnswer,
    summary="Ask Nexova's support agent",
    description="Runs the question through the agent graph. Every run leaves a trace on the server.",
    responses={401: {"description": "No valid session"}, 422: {"description": "The question is empty or the body is not just a question"},
               503: {"description": "The agent cannot answer right now (the reason is in the server log and in the trace)"}},
)
def ask(body: AgentQuestion, current: CurrentUser) -> AgentAnswer:
    try:
        run = run_agent(body.question, user=str(current.id), staff=current.role in (Role.admin, Role.manager))  # sign-up is public: only these roles are Nexova's own
    except AgentRunError as problem:  # a node failed
        logger.error("Agent run %s failed in the node %s: %s", problem.run_id, problem.node, problem.reason)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, UNAVAILABLE_MESSAGE, headers={"X-Agent-Run-Id": problem.run_id}) from None
    except Exception as problem:  # outside the nodes: the traces or the checkpoints cannot be written
        logger.error("The agent could not run: %s", type(problem).__name__)
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, UNAVAILABLE_MESSAGE) from None
    if run["status"] == "rejected":  # the graph refused the question and said why
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, run["error"])
    return AgentAnswer(answer=run["answer"], run_id=run["run_id"])


@router.get(
    "/guardrails/summary",
    response_model=GuardrailSummary,
    dependencies=[Depends(admin_only)],
    summary="How many times each guardrail of the agent was activated",
    description="Counts by guardrail and by kind of failure (security, content, structural). Admins only: it is about everybody's use of the agent. It holds no text.",
    responses={401: {"description": "No valid session"}, 403: {"description": "Admins only"}},
)
def guardrail_summary(since_days: Annotated[int | None, Query(ge=1, le=3650)] = None) -> GuardrailSummary:
    return GuardrailSummary(**events.summary(since_days))
