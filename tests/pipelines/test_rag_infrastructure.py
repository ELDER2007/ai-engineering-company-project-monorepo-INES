"""What the infrastructure of the knowledge base (RAG) says: Qdrant in ``docker-compose.yml``, its client in the dependencies and the example of settings.

Static: it needs neither Docker nor a running Qdrant.
"""

from __future__ import annotations

import re
from pathlib import Path

import pytest

yaml = pytest.importorskip("yaml")

REPO = Path(__file__).resolve().parents[2]
SERVICES = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))["services"]
VOLUMES = yaml.safe_load((REPO / "docker-compose.yml").read_text(encoding="utf-8"))["volumes"]
API = REPO / "services" / "api"
ENV_EXAMPLE = (API / ".env.example").read_text(encoding="utf-8")


def locked_client() -> str:
    lock = (API / "uv.lock").read_text(encoding="utf-8")
    return re.search(r'name = "qdrant-client"\nversion = "([^"]+)"', lock).group(1)


def test_qdrant_is_the_official_image_pinned_to_the_minor_version_of_the_client():
    image = SERVICES["qdrant"]["image"]
    found = re.fullmatch(r"qdrant/qdrant:v(\d+)\.(\d+)\.\d+", image)
    assert found, image
    assert found.groups() == tuple(locked_client().split(".")[:2])


def test_the_client_is_declared_where_docker_installs_it_and_where_uv_does():
    """Docker installs from requirements.txt, uv from pyproject.toml: they have to say the same."""
    for name in ("requirements.txt", "pyproject.toml"):
        assert re.search(r"(?m)^\s*\"?qdrant-client>=1\.\d+", (API / name).read_text(encoding="utf-8")), name


def test_qdrant_has_no_password_so_only_this_machine_reaches_it():
    assert SERVICES["qdrant"]["ports"] == ["127.0.0.1:${QDRANT_PORT:-6333}:6333"]


def test_the_index_survives_in_a_volume_and_there_is_a_healthcheck():
    assert "qdrant-data:/qdrant/storage" in SERVICES["qdrant"]["volumes"] and "qdrant-data" in VOLUMES
    assert SERVICES["qdrant"]["healthcheck"]["test"][:2] == ["CMD", "bash"] and SERVICES["qdrant"]["restart"] == "unless-stopped"


def test_qdrant_sends_no_usage_statistics():
    assert SERVICES["qdrant"]["environment"]["QDRANT__TELEMETRY_DISABLED"] == "true"


def test_the_api_reaches_it_by_service_name_and_does_not_depend_on_it_to_start():
    assert SERVICES["api"]["environment"]["QDRANT_URL"] == "${QDRANT_URL_DOCKER:-http://qdrant:6333}"
    assert "depends_on" not in SERVICES["api"]
    assert SERVICES["qdrant"]["networks"] == SERVICES["api"]["networks"]


def test_the_example_of_settings_names_the_two_models_apart_and_carries_no_value_for_them():
    assert "QDRANT_URL=http://localhost:6333" in ENV_EXAMPLE
    for name in ("LLM_BASE_URL", "LLM_API_KEY", "EMBEDDING_MODEL_ID", "GENERATION_MODEL_ID", "RAG_MIN_SCORE"):
        lines = [line for line in ENV_EXAMPLE.splitlines() if line.lstrip("# ").startswith(f"{name}=")]
        assert lines == [f"# {name}="], (name, lines)
