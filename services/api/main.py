"""Nexova centralized backend API — single FastAPI app, one router per
domain (see docs/ARCHITECTURE_PROPOSAL.md for the reasoning).
"""

from __future__ import annotations

import logging
import os
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware

from async_tasks.router import router as async_tasks_router
from async_tasks.router import warm_up as warm_up_task_queue
from auth.router import router as auth_router
from core import mailer
from core.config import get_allowed_origins, get_jwt_secret, get_password_reset_expire_minutes, get_telemetry_endpoint
from core.errors import (
    DatabaseUnavailableError,
    catch_unhandled_errors,
    database_unavailable_handler,
    validation_error_handler,
)
from core.logging_config import configure_logging
from core.schemas import HealthOut
from incidents.incident_router import router as incident_manager_router
from incidents.router import router as incidents_router
from inventory.database import get_engine as get_inventory_engine
from inventory.database import init_db as init_inventory_db
from inventory.seeding import seed_local_if_empty
from knowledge.router import router as knowledge_router
from profiles import service as profiles_service
from profiles.router import router as profiles_router
from reporting.database import init_reporting
from reporting.router import router as reporting_router
from rfp.router import init_tables as init_rfp_tables
from rfp.router import mark_interrupted as mark_interrupted_rfps
from rfp.router import router as rfp_router
from routers.inventory import router as inventory_router
from support_agent.router import router as agent_router
from suppliers.router import router as suppliers_router
from talent.router import router as talent_router
from telemetry.router import router as telemetry_router
from users import service as users_service
from users.router import public_router as users_public_router
from users.router import router as users_router


@asynccontextmanager
async def lifespan(_: FastAPI):
    logging.getLogger("telemetry").info("TELEMETRY_ENDPOINT = %s (informational: events are stored by this API)", get_telemetry_endpoint() or "not set")
    configure_logging()
    os.umask(0o077)  # the data files hold password hashes and personal data: owner only
    get_jwt_secret()  # fail at startup, not on the first login, if SECRET_KEY is invalid
    get_password_reset_expire_minutes()  # same for the reset-link lifetime and the mailer
    mailer.check_settings()
    users_service.bootstrap_first_user()
    users_service.migrate_legacy_users()
    profiles_service.migrate_legacy_profiles()
    users_service.sync_profiles()
    init_inventory_db()  # SQL tables (Supabase, or the local SQLite fallback); TinyDB is untouched
    seed_local_if_empty()
    init_reporting()  # `reporting` schema (pipeline results); telemetry_events is only ever read
    init_rfp_tables(get_inventory_engine())  # RFP intake tables, same database as the inventory
    mark_interrupted_rfps(get_inventory_engine())  # analyses cut by the previous stop must not look as still running
    warm_up_task_queue()  # background, best effort: the API starts and works without Redis
    yield


app = FastAPI(title="Nexova API", lifespan=lifespan)

# One line per request ("GET /api/incidents/summary → 200 | 41.2ms"): the evidence the caching decisions in
# CACHING_REPORT.md are based on. uvicorn only configures its own loggers, so this one gets its own handler.
timing_logger = logging.getLogger("api.timing")
timing_logger.setLevel(logging.INFO)
if not timing_logger.handlers:
    _handler = logging.StreamHandler()
    _handler.setFormatter(logging.Formatter("%(asctime)s %(message)s"))
    timing_logger.addHandler(_handler)
    timing_logger.propagate = False


@app.middleware("http")
async def timing_middleware(request: Request, call_next):
    start = time.perf_counter()
    response = await call_next(request)
    duration = (time.perf_counter() - start) * 1000  # ms
    query = f"?{request.url.query}" if request.url.query else ""
    cache = response.headers.get("X-Cache")  # set by core.cache.cached_json on the cached reads
    timing_logger.info(
        "%s %s%s → %s | %.1fms%s",
        request.method,
        request.url.path,
        query,
        response.status_code,
        duration,
        f" | cache {cache}" if cache else "",
    )
    return response

app.add_exception_handler(RequestValidationError, validation_error_handler)
app.add_exception_handler(DatabaseUnavailableError, database_unavailable_handler)

# Added before CORS so it sits inside it: a 500 still carries the CORS headers the browser needs.
app.middleware("http")(catch_unhandled_errors)

app.add_middleware(
    CORSMiddleware,
    allow_origins=get_allowed_origins(),
    allow_credentials=False,  # auth is a Bearer JWT in the Authorization header: no cookies
    allow_methods=["*"],
    allow_headers=["*"],
)

# Public: login (which is how a session starts), sign-up (POST /users), the
# forgotten-password pair (POST /auth/forgot-password, /auth/reset-password) and
# the liveness check below.
# Everything else is protected inside its own router.
app.include_router(auth_router, prefix="/auth")
app.include_router(users_router, prefix="/users")
app.include_router(users_public_router, prefix="/users")
app.include_router(profiles_router, prefix="/profiles")
app.include_router(incidents_router)  # CSV analysis; first, so its fixed paths win over /{ticket_id}
app.include_router(incident_manager_router)
app.include_router(suppliers_router, prefix="/suppliers")
app.include_router(suppliers_router, prefix="/api/suppliers", include_in_schema=False)
app.include_router(talent_router, prefix="/talent-applications")  # POST is public (website form); GET is admin-only
app.include_router(inventory_router)  # prefix="/inventory" is set on the router itself
app.include_router(telemetry_router, prefix="/telemetry")  # public: validates and stores the events
app.include_router(reporting_router)  # prefix="/reporting" is set on the router itself
app.include_router(async_tasks_router)  # DEV-55: POST /tasks/pipeline-runs and GET /tasks/{task_id}; Redis is not needed to start
app.include_router(rfp_router)  # prefix="/rfp" is set on the router itself; admins and managers only
app.include_router(knowledge_router)  # RAG: POST /knowledge/query; Qdrant is not needed to start
app.include_router(agent_router)  # the same knowledge base as a LangGraph graph: POST /agent/query; the graph is compiled on import


@app.get("/health", response_model=HealthOut)
async def health() -> HealthOut:
    return HealthOut(status="ok")
