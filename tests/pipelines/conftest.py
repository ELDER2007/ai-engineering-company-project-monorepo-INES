"""Fixtures of the pipeline's own tests. They do not need the API: only ``data/``.

Run them from the repository root:      python -m pytest tests/pipelines
or from services/api (its pytest setup): python -m pytest ../../tests/pipelines
"""

from __future__ import annotations

import importlib.util
import os
import sys
from pathlib import Path

# Set before anything imports the pipeline: no retry waits in tests, and never read a developer's real services/api/.env.
os.environ.setdefault("PIPELINE_RETRIES", "0")
os.environ.setdefault("PIPELINE_ENV_FILE", "/nonexistent/.env")
sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # the repository root, so `data.` can be imported

import pytest  # noqa: E402

# This folder holds the tests of three projects. Those of the weekly performance pipeline and of the knowledge base (RAG) need the libraries of services/api;
# the sales forecast has an environment of its own (the ``uv`` project of the root of the repository) without them. There, and ONLY where they are missing,
# those files are not collected, and pytest says so at the end: otherwise ``uv run pytest tests/pipelines`` would stop with import errors before running
# anything. The RAG files are only left out in that environment: where the pipeline's libraries are installed, a missing ``qdrant_client`` makes them FAIL.
WEEKLY_PIPELINE_TESTS = ["test_cli.py", "test_operations.py", "test_pipeline.py", "test_subflows.py", "test_verify_roles.py"]
MISSING_FOR_THE_WEEKLY_PIPELINE = [name for name in ("prefect", "sqlalchemy") if importlib.util.find_spec(name) is None]
RAG_TESTS_THAT_NEED_QDRANT = ["test_rag.py", "test_rag_eval.py", "test_rag_indexing.py", "test_rag_models.py"]
RAG_LEFT_OUT = RAG_TESTS_THAT_NEED_QDRANT if MISSING_FOR_THE_WEEKLY_PIPELINE and importlib.util.find_spec("qdrant_client") is None else []
AGENT_LEFT_OUT = ["test_agent_graph.py", "test_agent_evals.py", "test_agent_tools.py", "test_agent_llm_router.py"] if MISSING_FOR_THE_WEEKLY_PIPELINE and importlib.util.find_spec("langgraph") is None else []  # same rule
collect_ignore = [*(WEEKLY_PIPELINE_TESTS if MISSING_FOR_THE_WEEKLY_PIPELINE else []), *RAG_LEFT_OUT, *AGENT_LEFT_OUT]


def pytest_terminal_summary(terminalreporter):
    if MISSING_FOR_THE_WEEKLY_PIPELINE:
        terminalreporter.write_line(
            f"NOT RUN here ({', '.join(MISSING_FOR_THE_WEEKLY_PIPELINE)} not installed): the {len(WEEKLY_PIPELINE_TESTS)} test files of the weekly performance "
            f"pipeline ({', '.join(WEEKLY_PIPELINE_TESTS)}). Run them with the environment of services/api.", yellow=True)
    if RAG_LEFT_OUT:
        terminalreporter.write_line(
            f"NOT RUN here (qdrant_client not installed): {len(RAG_LEFT_OUT)} test files of the knowledge base ({', '.join(RAG_LEFT_OUT)}). "
            "Run them with the environment of services/api.", yellow=True)
    if AGENT_LEFT_OUT:
        terminalreporter.write_line("NOT RUN here (langgraph not installed): the tests and evals of the support agent (test_agent_graph.py, test_agent_evals.py, test_agent_tools.py). Run them with the environment of services/api.", yellow=True)


@pytest.fixture(scope="session")
def prefect_runtime(tmp_path_factory):
    """Prefect's own throw-away database, and its cached results in a folder of this session (its test harness isolates the
    database but not the result storage, which would otherwise be ``~/.prefect/storage`` and leak between sessions).

    NOT automatic: only the tests that RUN flows ask for it (``test_subflows.py``). The unit tests of the tasks
    (``test_pipeline.py``) call the task functions directly and need no Prefect server at all."""
    from prefect.settings import PREFECT_LOCAL_STORAGE_PATH, temporary_settings
    from prefect.testing.utilities import prefect_test_harness

    with temporary_settings({PREFECT_LOCAL_STORAGE_PATH: str(tmp_path_factory.mktemp("prefect-results"))}):
        with prefect_test_harness():
            yield


@pytest.fixture(autouse=True)
def data_dir(tmp_path, monkeypatch):
    """The raw and eval files of the tests go to a temp folder, never to the repo's data/."""
    monkeypatch.setenv("PIPELINE_DATA_DIR", str(tmp_path / "data"))
    return tmp_path / "data"


@pytest.fixture()
def engines(tmp_path):
    """``(source, target)``: a database with demo ``telemetry_events`` and one for the ``reporting`` schema, both throw-away."""
    from data.pipelines.weekly_office_performance import storage
    from data.pipelines.weekly_office_performance.seed_telemetry import seed_telemetry

    source = storage.build_engine(f"sqlite:///{tmp_path / 'telemetry.sqlite'}")
    target = storage.build_engine(f"sqlite:///{tmp_path / 'reporting.sqlite'}")
    seed_telemetry(source)
    storage.create_reporting_schema(target)
    yield source, target
    source.dispose()
    target.dispose()


def pytest_terminal_summary(terminalreporter):
    """At the end of a test session: how many times each guardrail of the support agent was activated (only if the session used the agent)."""
    try:
        from support_agent.guardrails import events
    except Exception:  # noqa: BLE001 - the environments without the libraries of services/api (the sales forecast) have no agent to report on
        return
    shown = events.session_summary()
    if not shown["total"]:
        return
    terminalreporter.section("guardrails activated in this test session")
    terminalreporter.write_line(f"total {shown['total']}: " + ", ".join(f"{kind} {count}" for kind, count in shown["by_kind"].items()))
    for item in shown["guardrails"]:
        terminalreporter.write_line(f"  {item['count']:>4}  {item['guardrail']}.{item['code']}  ({item['kind']}, {item['action']})")
