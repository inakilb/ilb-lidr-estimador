"""Folder structure required by the course (spec: project-structure, ci-pipeline)."""

import shutil
import subprocess

import pytest

from helpers import REPO_ROOT

REQUIRED_PATHS = [
    "app/__init__.py",
    "app/main.py",
    "app/config.py",
    "app/routers/__init__.py",
    "app/routers/estimations.py",
    "app/services/__init__.py",
    "app/services/llm_service.py",
    "app/prompts/__init__.py",
    "app/prompts/loader.py",
    "app/prompts/estimation/v1/system.j2",
    "app/prompts/estimation/v1/user.j2",
    "app/prompts/estimation/v1/examples.j2",
    ".env.example",
    ".gitignore",
    "pyproject.toml",
    "uv.lock",
    "README.md",
]

PACKAGES = ["app", "app/routers", "app/services", "app/prompts"]


@pytest.mark.parametrize("path", REQUIRED_PATHS)
def test_required_path_exists(path):
    assert (REPO_ROOT / path).is_file(), f"missing required file: {path}"


def test_session_2_context_package_removed():
    # Session 4 layout: the examples live in app/prompts/estimation/v1/examples.j2.
    assert not (REPO_ROOT / "app" / "context").exists()


@pytest.mark.parametrize("package", PACKAGES)
def test_every_package_has_init(package):
    assert (REPO_ROOT / package / "__init__.py").is_file(), (
        f"package without __init__.py: {package}"
    )


def test_required_modules_import():
    import app.config
    import app.main
    import app.prompts.loader
    import app.routers.estimations
    import app.services.llm_service  # noqa: F401


def test_requires_python_311():
    assert 'requires-python = ">=3.11"' in (REPO_ROOT / "pyproject.toml").read_text()


@pytest.mark.skipif(
    shutil.which("git") is None or not (REPO_ROOT / ".git").exists(),
    reason="needs git and a git checkout",
)
def test_env_file_is_gitignored():
    result = subprocess.run(["git", "check-ignore", "-q", ".env"], cwd=REPO_ROOT, check=False)
    assert result.returncode == 0, ".env is not ignored by git"


def test_env_example_has_only_empty_values():
    expected = {
        "OPENAI_API_KEY",
        "ANTHROPIC_API_KEY",
        "LLM_PROVIDER",
        "LLM_MODEL",
        "LLM_PROVIDERS",
        "APP_ENV",
        "LOG_LEVEL",
        "CORS_ALLOWED_ORIGINS",
        "REDIS_URL",
        "REDIS_USERNAME",
        "REDIS_PASSWORD",
        "CACHE_TTL_SECONDS",
        "ESTIMATOR_API_BASE_URL",  # read only by the chat (api_client.ChatSettings)
        "GEMINI_API_KEY",
        "ANTHROPIC_MODELS",
        "OPENAI_MODELS",
        "GEMINI_MODELS",
    }
    found = {}
    for line in (REPO_ROOT / ".env.example").read_text().splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            key, _, value = line.partition("=")
            found[key.strip()] = value.strip()
    assert set(found) == expected
    assert all(value == "" for value in found.values()), (
        f"non-empty values in .env.example: {found}"
    )


def test_extra_folders_do_not_break_structure():
    # Additions outside the course layout are allowed (e.g. transcripciones/, openspec/, tests/).
    assert (REPO_ROOT / "transcripciones").is_dir()
    for path in REQUIRED_PATHS:
        assert (REPO_ROOT / path).is_file()


def _names(deps: list[str]) -> set[str]:
    return {dep.split(">")[0].split("=")[0].split("[")[0].strip() for dep in deps}


def test_declared_dependencies():
    import tomllib

    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    runtime = _names(pyproject["project"]["dependencies"])
    required = {"fastapi", "uvicorn", "pydantic-settings", "python-dotenv"}
    assert required <= runtime, f"missing runtime dependencies: {required - runtime}"
    # One LLM call path (LiteLLM); openai stays declared (LiteLLM uses it; course setup lists it).
    assert {"litellm", "openai", "tenacity"} <= runtime  # tenacity: LiteLLM's retries need it
    assert "anthropic" not in runtime, "Anthropic is reached through LiteLLM"

    # The chat UI: group `ui`, installed by default (uv sync, requirements.txt), not in the image.
    assert "redis" in runtime, "the response cache client must be a runtime dependency"
    # The SSE response of POST /api/v1/estimate/stream (closes the stream on disconnect).
    assert "sse-starlette" in runtime
    assert "fakeredis" in _names(pyproject["dependency-groups"]["dev"])
    assert "fakeredis" not in runtime
    ui = _names(pyproject["dependency-groups"]["ui"])
    assert {"streamlit", "markdown", "httpx"} <= ui, f"missing ui dependencies: {ui}"
    assert not {"streamlit", "markdown"} & runtime
    assert "ui" in pyproject["tool"]["uv"]["default-groups"]


def test_requirements_txt_includes_the_ui():
    lines = (REPO_ROOT / "requirements.txt").read_text().splitlines()
    for package in ("litellm", "sse-starlette", "streamlit", "markdown", "redis"):
        assert any(line.startswith(f"{package}==") for line in lines), package
    for package in ("fakeredis", "anthropic"):
        assert not any(line.startswith(f"{package}==") for line in lines), package


COMPROMISED_LITELLM = {"1.82.7", "1.82.8", "1.107.0"}


def test_requirements_txt_has_hashes():
    text = (REPO_ROOT / "requirements.txt").read_text()
    pins = [line for line in text.splitlines() if "==" in line and not line.startswith("#")]
    assert pins and "--hash=sha256:" in text
    # Every pinned package is followed by its hashes (pip then verifies all of them).
    assert text.count("==") <= text.count("--hash=sha256:")


def test_litellm_pinned_safely():
    import tomllib

    pyproject = tomllib.loads((REPO_ROOT / "pyproject.toml").read_text())
    (pin,) = [d for d in pyproject["project"]["dependencies"] if d.startswith("litellm")]
    assert pin.startswith("litellm=="), "litellm must be pinned to one exact version"
    assert pin.split("==")[1] not in COMPROMISED_LITELLM
    uv = pyproject["tool"]["uv"]
    (constraint,) = [c for c in uv["constraint-dependencies"] if c.startswith("litellm")]
    for version in COMPROMISED_LITELLM:
        assert f"!={version}" in constraint
    assert uv["exclude-newer-package"]["litellm"] == "7 days"
