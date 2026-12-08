"""GET /api/v1/config and GET /api/v1/context (spec: config-endpoints)."""

import json

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.context.examples import ESTIMATION_EXAMPLES
from app.main import app
from app.routers.estimations import settings_dependency
from app.services.llm_service import build_system_prompt
from helpers import (
    FAKE_ANTHROPIC_KEY,
    FAKE_GEMINI_KEY,
    FAKE_OPENAI_KEY,
    FAKE_REDIS_PASSWORD,
    FAKE_REDIS_URL,
    make_settings,
)


@pytest.fixture
def get(fake_llm):
    """`get(path, settings)`: GET on the real app with those settings. `fake_llm` with no fake
    installed makes any LLM call fail the test."""

    def request(path: str, settings=None):
        if settings is not None:
            app.dependency_overrides[settings_dependency] = lambda: settings
        with TestClient(app) as client:
            return client.get(f"/api/v1{path}")

    yield request
    app.dependency_overrides.clear()


ANTHROPIC_MODELS = [
    "claude-haiku-4-5",
    "claude-haiku-5-5",
    "claude-sonnet-5-5",
    "claude-sonnet-5",
    "claude-opus-5-5",
]
OPENAI_MODELS = ["gpt-4o-mini", "gpt-6-luna", "gpt-6.2-sol", "gpt-6.1-sol", "gpt-6.2-astra"]


def both_keys(**overrides):
    return make_settings(openai_api_key=SecretStr(FAKE_OPENAI_KEY), **overrides)


# --------------------------------------------------------------------------- /config


def test_one_provider(get):
    response = get("/config", make_settings())
    assert response.status_code == 200
    body = response.json()
    assert (body["provider"], body["model"]) == ("anthropic", "claude-haiku-4-5")
    assert body["cache_enabled"] is False
    [anthropic] = body["providers"]
    assert anthropic == {
        "name": "anthropic",
        "default_model": "claude-haiku-4-5",
        "models": ANTHROPIC_MODELS,
        "fallbacks": [],
    }


def test_both_providers_with_fallback(get):
    body = get("/config", both_keys(llm_providers=["anthropic", "openai"])).json()
    names = [p["name"] for p in body["providers"]]
    assert names == ["anthropic", "openai"]
    anthropic, openai = body["providers"]
    assert anthropic["fallbacks"] == [{"provider": "openai", "model": "gpt-4o-mini"}]
    assert openai["fallbacks"] == [{"provider": "anthropic", "model": "claude-haiku-4-5"}]
    assert openai["default_model"] == "gpt-4o-mini"
    assert openai["models"] == OPENAI_MODELS


def test_both_keys_without_fallback(get):
    body = get("/config", both_keys()).json()
    assert [p["name"] for p in body["providers"]] == ["anthropic", "openai"]
    assert all(p["fallbacks"] == [] for p in body["providers"])


def test_configured_model_outside_the_catalog(get):
    body = get("/config", make_settings(llm_model="claude-future-9")).json()
    assert body["model"] == "claude-future-9"
    [anthropic] = body["providers"]
    assert anthropic["default_model"] == "claude-future-9"
    assert anthropic["models"][0] == "claude-future-9"


def test_cache_configured_without_its_details(get, monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError("GET /config must not contact Redis")

    monkeypatch.setattr("redis.Redis.from_url", forbidden)
    settings = make_settings(
        redis_url=FAKE_REDIS_URL,
        redis_username="estimator",
        redis_password=SecretStr(FAKE_REDIS_PASSWORD),
    )
    response = get("/config", settings)
    assert response.json()["cache_enabled"] is True
    for secret in (FAKE_REDIS_URL, "cache.test", FAKE_REDIS_PASSWORD, 'estimator"'):
        assert secret not in response.text


def test_no_secrets_or_key_names(get):
    text = get("/config", both_keys(llm_providers=["anthropic", "openai"])).text
    for secret in (FAKE_ANTHROPIC_KEY, FAKE_OPENAI_KEY, "API_KEY", "api_key"):
        assert secret not in text


def test_invalid_configuration_is_a_500(get, monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "anthropic")  # no key: the settings fail to load
    response = get("/config")
    assert response.status_code == 500
    assert response.json()["detail"].startswith("Service misconfigured")
    assert "ANTHROPIC_API_KEY" in response.json()["detail"]


# --------------------------------------------------------------------------- /context


def test_prompts_match_what_the_llm_receives(get):
    response = get("/context", make_settings())
    assert response.status_code == 200
    prompts = response.json()["system_prompts"]
    assert prompts["with_examples"] == build_system_prompt(True)
    assert prompts["without_examples"] == build_system_prompt(False)


def test_examples_listed(get):
    examples = get("/context", make_settings()).json()["examples"]
    assert examples == [
        {"meeting_summary": e["meeting_summary"], "estimation": e["estimation"]}
        for e in ESTIMATION_EXAMPLES
    ]


def test_context_with_invalid_configuration_is_a_500(get):
    assert get("/context").status_code == 500


# --------------------------------------------------------------------------- OpenAPI


def test_routes_in_openapi():
    with TestClient(app) as client:
        schema = client.get("/openapi.json").json()
    for path in ("/api/v1/config", "/api/v1/context"):
        operation = schema["paths"][path]["get"]
        assert operation["tags"] == ["config"] and operation["summary"]
        assert "$ref" in operation["responses"]["200"]["content"]["application/json"]["schema"]


def test_three_providers(get):
    settings = make_settings(
        llm_provider="gemini",
        gemini_api_key=SecretStr(FAKE_GEMINI_KEY),
        openai_api_key=SecretStr(FAKE_OPENAI_KEY),
    )
    body = get("/config", settings).json()
    assert (body["provider"], body["model"]) == ("gemini", "gemini-3.5-flash-lite")
    assert [p["name"] for p in body["providers"]] == ["gemini", "anthropic", "openai"]
    assert body["providers"][0]["models"][0] == "gemini-3.5-flash-lite"
    assert FAKE_GEMINI_KEY not in json.dumps(body)


def test_models_follow_the_list(get):
    body = get("/config", both_keys(openai_models=["gpt-6.2-sol", "gpt-4o-mini"])).json()
    openai = body["providers"][1]
    assert openai["default_model"] == "gpt-6.2-sol"
    assert openai["models"] == ["gpt-6.2-sol", "gpt-4o-mini"]
