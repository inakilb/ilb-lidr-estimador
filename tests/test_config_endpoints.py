"""GET /api/v1/config and GET /api/v1/context (spec: config-endpoints)."""

import json

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app.main import app
from app.prompts.loader import load_examples, select_examples
from app.routers.estimations import settings_dependency
from app.schemas.parameters import (
    DEFAULT_PROMPT_PARAMETERS,
    DetailLevel,
    OutputFormat,
    ProjectType,
    PromptParameters,
)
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
    selected = select_examples("v3", DEFAULT_PROMPT_PARAMETERS.project_type)
    assert examples == [
        {
            "meeting_summary": e.meeting_summary,
            "estimation": e.estimation,
            "project_type": e.project_type.value,
        }
        for e in selected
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


# --------------------------------------------------------------------------- prompt parameters


def test_config_lists_the_prompt_parameters(get):
    body = get("/config", make_settings()).json()
    assert body["prompt_version"] == "v3"
    assert body["prompt_versions"] == ["v1", "v2", "v3"]
    assert body["parameters"] == {
        "project_type": {
            "values": [
                "mobile_app",
                "web_saas",
                "internal_tool",
                "data_pipeline",
                "website",
                "ecommerce",
            ],
            "default": "web_saas",
        },
        "detail_level": {"values": ["summary", "medium", "detailed"], "default": "detailed"},
        "output_format": {
            "values": ["phases_table", "line_items", "narrative"],
            "default": "phases_table",
        },
    }


def test_context_defaults_to_the_default_parameters(get):
    body = get("/context", make_settings()).json()
    assert (body["prompt_version"], body["project_type"], body["detail_level"]) == (
        "v3",
        "web_saas",
        "detailed",
    )
    assert body["output_format"] == "phases_table"
    assert body["system_prompts"]["with_examples"] == build_system_prompt(
        True, DEFAULT_PROMPT_PARAMETERS
    )


def test_context_for_chosen_parameters(get):
    query = "project_type=ecommerce&detail_level=summary&output_format=narrative"
    body = get(f"/context?{query}", make_settings()).json()
    chosen = PromptParameters(ProjectType.ECOMMERCE, DetailLevel.SUMMARY, OutputFormat.NARRATIVE)
    assert body["system_prompts"] == {
        "with_examples": build_system_prompt(True, chosen),
        "without_examples": build_system_prompt(False, chosen),
    }
    assert (body["project_type"], body["detail_level"], body["output_format"]) == (
        "ecommerce",
        "summary",
        "narrative",
    )


def test_context_rejects_an_unknown_parameter_value(get):
    assert get("/context?output_format=pdf", make_settings()).status_code == 422


# --------------------------------------------------------------------------- prompt versions


def test_context_of_another_version(get):
    body = get("/context?prompt_version=v2&project_type=mobile_app", make_settings()).json()
    mobile = PromptParameters(
        ProjectType.MOBILE_APP, DetailLevel.DETAILED, OutputFormat.PHASES_TABLE
    )
    assert body["prompt_version"] == "v2"
    assert body["system_prompts"]["with_examples"] == build_system_prompt(True, mobile, "v2")
    assert len(body["examples"]) == len(load_examples("v2")) == 7
    assert {e["project_type"] for e in body["examples"]} == {None}


def test_context_examples_of_the_type_in_v3(get):
    body = get("/context?project_type=data_pipeline", make_settings()).json()
    assert body["prompt_version"] == "v3" and len(body["examples"]) >= 3
    assert {e["project_type"] for e in body["examples"]} == {"data_pipeline"}


@pytest.mark.parametrize("version", ["v9", "../v1", "V3", "latest"])
def test_context_rejects_an_unknown_version(get, version):
    response = get(f"/context?prompt_version={version}", make_settings())
    assert response.status_code == 422
    assert "Available: v1, v2, v3" in response.json()["detail"]
