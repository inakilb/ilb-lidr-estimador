"""Shared fixtures: test isolation, fake LLM clients and an HTTP client on the real app.

Every test runs offline: no `.env` is read, no configuration variables leak in from the
environment, and the LLM SDK clients are replaced by fakes that record their calls.
"""

import logging
from pathlib import Path
from typing import Any

import pytest
import structlog
from fastapi.testclient import TestClient

from app import config, logging_config
from app.services import cache, llm_service
from helpers import (
    REPO_ROOT,
    FakeLLMClient,
    anthropic_response,
    gemini_response,
    make_settings,
    openai_response,
)

CONFIG_VARS = (
    "OPENAI_API_KEY",
    "ANTHROPIC_API_KEY",
    "GEMINI_API_KEY",
    "ANTHROPIC_MODELS",
    "OPENAI_MODELS",
    "GEMINI_MODELS",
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
    "ESTIMATOR_API_BASE_URL",
)


@pytest.fixture(autouse=True)
def isolated(monkeypatch: pytest.MonkeyPatch, tmp_path: Path):
    """Run each test with no config env vars, in an empty folder (no .env), with fresh caches
    and logging state."""
    for var in CONFIG_VARS:
        monkeypatch.delenv(var, raising=False)
    monkeypatch.chdir(tmp_path)
    config.get_settings.cache_clear()
    llm_service.build_system_prompt.cache_clear()
    cache.clear_clients()
    structlog.contextvars.clear_contextvars()
    yield
    config.get_settings.cache_clear()
    llm_service.build_system_prompt.cache_clear()
    cache.clear_clients()
    structlog.contextvars.clear_contextvars()
    _reset_logging()


def _reset_logging() -> None:
    """Undo `configure_logging` (run by the app's startup): handler, levels, uvicorn loggers."""
    root = logging.getLogger()
    for handler in [h for h in root.handlers if isinstance(h, logging_config._AppHandler)]:
        root.removeHandler(handler)
    root.setLevel(logging.WARNING)
    logging.getLogger("app").setLevel(logging.NOTSET)
    logging.getLogger(logging_config.UVICORN_ACCESS_LOGGER).disabled = False


@pytest.fixture
def repo_root() -> Path:
    return REPO_ROOT


@pytest.fixture
def fake_llm(monkeypatch: pytest.MonkeyPatch) -> dict[str, FakeLLMClient]:
    """Replace the service's LiteLLM seam with fakes chosen by the model prefix
    (`anthropic/...`, `openai/...`). A provider with no fake installed fails the test."""
    fakes: dict[str, FakeLLMClient] = {}

    def completion(**kwargs: Any) -> Any:
        prefix = kwargs["model"].split("/", 1)[0]
        if prefix not in fakes:
            raise AssertionError(f"unexpected LLM call to provider {prefix!r}")
        return fakes[prefix](**kwargs)

    monkeypatch.setattr(llm_service, "_completion", completion)
    return fakes


@pytest.fixture
def fake_anthropic(fake_llm):
    """Install a fake Anthropic answer; call `fake_anthropic(result)` to set what it returns."""

    def install(result: Any = None) -> FakeLLMClient:
        fake_llm["anthropic"] = FakeLLMClient(anthropic_response() if result is None else result)
        return fake_llm["anthropic"]

    return install


@pytest.fixture
def fake_gemini(fake_llm):
    """Install a fake Gemini answer; call `fake_gemini(result)` to set what it returns."""

    def install(result: Any = None) -> FakeLLMClient:
        fake_llm["gemini"] = FakeLLMClient(gemini_response() if result is None else result)
        return fake_llm["gemini"]

    return install


@pytest.fixture
def fake_openai(fake_llm):
    """Install a fake OpenAI answer; call `fake_openai(result)` to set what it returns."""

    def install(result: Any = None) -> FakeLLMClient:
        fake_llm["openai"] = FakeLLMClient(openai_response() if result is None else result)
        return fake_llm["openai"]

    return install


# --------------------------------------------------------------------------- HTTP client


@pytest.fixture
def api_client():
    """TestClient on the real app, with settings overridden to fake-key settings."""
    from app.main import app
    from app.routers.estimations import settings_dependency

    settings = make_settings()
    app.dependency_overrides[settings_dependency] = lambda: settings
    with TestClient(app) as client:
        client.settings = settings  # type: ignore[attr-defined]
        yield client
    app.dependency_overrides.clear()
