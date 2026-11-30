"""Docker files, checked as text so the suite needs no Docker (spec: docker-support)."""

import re

import yaml

from helpers import REPO_ROOT

DOCKERFILE = (REPO_ROOT / "Dockerfile").read_text()
DOCKERIGNORE = {
    line.strip()
    for line in (REPO_ROOT / ".dockerignore").read_text().splitlines()
    if line.strip() and not line.startswith("#")
}
COMPOSE = yaml.safe_load((REPO_ROOT / "docker-compose.yml").read_text())


def instructions(keyword: str) -> list[str]:
    return [line for line in DOCKERFILE.splitlines() if line.startswith(keyword + " ")]


def test_multi_stage_python_311_slim():
    froms = instructions("FROM")
    assert len(froms) == 2
    assert all(line.startswith("FROM python:3.11-slim") for line in froms)
    assert (REPO_ROOT / ".python-version").read_text().strip() == "3.11"


def test_uv_pinned_and_locked_sync():
    uv_copy = next(line for line in instructions("COPY") if "astral-sh/uv" in line)
    assert re.search(r"astral-sh/uv:\d+\.\d+\.\d+ ", uv_copy), (
        "uv image must be pinned to a version"
    )
    assert "uv sync --locked --no-default-groups --no-install-project" in DOCKERFILE


def test_runs_as_non_root_before_cmd():
    lines = DOCKERFILE.splitlines()
    user_line = next(i for i, line in enumerate(lines) if line.startswith("USER "))
    cmd_line = next(i for i, line in enumerate(lines) if line.startswith("CMD "))
    assert lines[user_line].split()[1] != "root" and user_line < cmd_line


def test_healthcheck_requires_status_ok():
    healthcheck = DOCKERFILE.split("HEALTHCHECK", 1)[1].split('\nCMD ["uvicorn"', 1)[0]
    assert "/health" in healthcheck and "status" in healthcheck and "'ok'" in healthcheck
    assert "curl" not in healthcheck


def test_uvicorn_command_and_port():
    assert 'CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]' in DOCKERFILE
    assert "EXPOSE 8000" in DOCKERFILE


def test_no_env_file_or_secrets_in_image():
    copies = " ".join(instructions("COPY"))
    assert ".env" not in copies
    assert not re.search(r"^ENV .*(API_KEY|LLM_PROVIDER|LLM_MODEL)", DOCKERFILE, re.MULTILINE)


def test_dockerignore_keeps_secrets_and_noise_out():
    assert {".env", ".git", ".venv", "tests", "_docs", "openspec"} <= DOCKERIGNORE


def test_compose_development_service():
    service = COMPOSE["services"]["estimator"]
    assert service["env_file"] == [".env"]
    assert "8000:8000" in service["ports"]
    assert "./app:/app/app" in service["volumes"]
    assert "--reload" in service["command"]
    assert "status" in " ".join(service["healthcheck"]["test"])
    assert "version" not in COMPOSE
