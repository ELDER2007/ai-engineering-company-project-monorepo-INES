"""Routes of the knowledge base, under ``/knowledge``. HTTP only: the handler calls ``query()`` of ``data/pipelines/rag.py`` and nothing else.

Same convention as the rest of the API (reporting, suppliers, inventory): the WHOLE router needs a valid session (``get_current_user``), so a route
added later is protected by default. Any signed-in user may ask: the people it is for (SDRs and account managers) are not administrators.

The client only ever receives the answer of the model. What the search found, with its scores, stays in the server log (see ``retrieve()``).

The handler is a plain ``def`` so FastAPI runs the blocking search and model calls in its thread pool.
"""

from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, status

from auth.dependencies import get_current_user
from core.errors import UNAVAILABLE_MESSAGE
from data.pipelines.rag import KnowledgeBaseError, query

from .schemas import KnowledgeAnswer, KnowledgeQuestion

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/knowledge", tags=["knowledge base"], dependencies=[Depends(get_current_user)])


@router.post(
    "/query",
    response_model=KnowledgeAnswer,
    summary="Ask Nexova's knowledge base",
    description="A question in natural language from a salesperson. The answer is written by the model from the company documents.",
    responses={401: {"description": "No valid session"}, 503: {"description": "The knowledge base cannot answer right now (the reason is in the server log)"}},
)
def ask(body: KnowledgeQuestion) -> KnowledgeAnswer:
    try:
        return KnowledgeAnswer(answer=query(body.question))
    except KnowledgeBaseError as problem:  # not set up, not indexed, Qdrant or a model unreachable
        logger.error("The knowledge base cannot answer: %s", problem)  # the reason is for us: the client gets a generic sentence
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, UNAVAILABLE_MESSAGE) from None
