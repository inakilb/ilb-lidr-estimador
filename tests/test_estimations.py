"""POST /api/v1/estimate: validation, response, error mapping, settings (spec: estimate-endpoint)."""

import json
from dataclasses import replace
from datetime import datetime

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

import app.routers.estimations as est
from app.config import Settings
from app.main import app
from app.schemas.parameters import (
    DEFAULT_PROMPT_PARAMETERS,
    DetailLevel,
    OutputFormat,
    ProjectType,
    PromptParameters,
)
from app.schemas.results import EstimationResult
from app.services.evaluation import evaluate_estimation
from app.services.llm_service import (
    IncompleteEstimationError,
    LLMUpstreamError,
    ProviderNotConfiguredError,
    UnsupportedModelError,
    UnsupportedProviderError,
)
from helpers import FAKE_ANTHROPIC_KEY, PARAMS

URL = "/api/v1/estimate"
VALID_TRANSCRIPTION = "Necesitamos una web corporativa con blog, formulario y área de clientes."
RESULT = EstimationResult(
    estimation="## Estimación: X",
    model="claude-haiku-4-5",
    provider="anthropic",
    input_tokens=111,
    output_tokens=800,
    cache_read_input_tokens=6736,
    cache_creation_input_tokens=0,
    estimated_cost_usd=0.0049,
    prompt_version="v3",
)


@pytest.fixture
def service(monkeypatch):
    """Replace the LLM service in the router; `service(result_or_error)` sets its behavior."""
    calls = []

    def install(behavior=RESULT):
        def fake(description, settings, **options):
            calls.append((description, settings, options))
            if isinstance(behavior, BaseException):
                raise behavior
            # Like the real service: evaluate unless the request skipped it.
            evaluation = (
                evaluate_estimation(behavior.estimation) if options.get("evaluate", True) else None
            )
            return replace(
                behavior,
                use_examples=options.get("use_examples", True),
                parameters=options.get("parameters", behavior.parameters),
                prompt_version=options.get("prompt_version", behavior.prompt_version),
                evaluation=evaluation,
            )

        monkeypatch.setattr(est, "generate_estimation", fake)
        return calls

    return install


def test_success_returns_course_fields_and_extras(api_client, service):
    calls = service()
    response = api_client.post(
        URL, json={**PARAMS, "description": f"  {VALID_TRANSCRIPTION}  ", "extra": "ignored"}
    )
    assert response.status_code == 200
    body = response.json()
    assert set(body) == {
        "estimation",
        "model",
        "provider",
        "usage",
        "estimated_cost_usd",
        "generated_at",
        "use_examples",
        "prompt_version",
        "project_type",
        "detail_level",
        "output_format",
        "llm_duration_ms",
        "first_token_ms",
        "validation",
        "cache",
        "fallback",
    }
    assert body["prompt_version"] == "v3"
    assert {k: body[k] for k in PARAMS} == PARAMS
    assert body["cache"] == {"status": "disabled"}
    assert body["fallback"] is None
    assert (body["estimation"], body["model"], body["provider"]) == (
        "## Estimación: X",
        "claude-haiku-4-5",
        "anthropic",
    )
    assert body["usage"] == {
        "input_tokens": 111,
        "output_tokens": 800,
        "cache_read_input_tokens": 6736,
        "cache_creation_input_tokens": 0,
    }
    assert body["estimated_cost_usd"] == 0.0049
    generated_at = datetime.fromisoformat(body["generated_at"])
    assert generated_at.utcoffset().total_seconds() == 0
    assert calls[0][0] == VALID_TRANSCRIPTION  # trimmed
    assert calls[0][1] is api_client.settings  # overridden settings reach the service


@pytest.mark.parametrize(
    "body",
    [
        {},
        {**PARAMS, "description": ""},
        {**PARAMS, "description": "   \n"},
        {**PARAMS, "description": "x" * 50_001},
        {**PARAMS, "description": 123},
    ],
    ids=["missing", "empty", "whitespace", "too-long", "not-a-string"],
)
def test_invalid_request_is_422_without_calling_the_service(api_client, service, body):
    calls = service()
    assert api_client.post(URL, json=body).status_code == 422
    assert calls == []


@pytest.mark.parametrize(
    "transcription",
    ["x" * 49, "   " + "x" * 49 + "   "],
    ids=["49-chars", "49-chars-padded"],
)
def test_too_short_is_422_with_minimum_in_message(api_client, service, transcription):
    calls = service()
    response = api_client.post(URL, json={**PARAMS, "description": transcription})
    assert response.status_code == 422
    assert "at least 50 characters" in response.text
    assert calls == []


def test_minimum_length_accepted_and_trimmed(api_client, service):
    calls = service()
    response = api_client.post(URL, json={**PARAMS, "description": "  " + "y" * 50 + "  "})
    assert response.status_code == 200
    assert calls[0][0] == "y" * 50


def test_max_length_accepted(api_client, service):
    service()
    assert api_client.post(URL, json={**PARAMS, "description": "x" * 50_000}).status_code == 200


@pytest.mark.parametrize(
    ("error", "status", "retry_after"),
    [
        (UnsupportedProviderError("LLM provider 'gemini' is not implemented"), 501, None),
        (
            LLMUpstreamError("LLM API error 429: rate limited.", retryable=True, status_code=429),
            503,
            "30",
        ),
        (LLMUpstreamError("The LLM API timed out.", retryable=True), 503, "30"),
        (
            LLMUpstreamError(
                "LLM API error 401: invalid API key.", retryable=False, status_code=401
            ),
            502,
            None,
        ),
        (
            LLMUpstreamError(
                "LLM API error 429: no credits (quota exhausted).", retryable=False, status_code=429
            ),
            502,
            None,
        ),
        (IncompleteEstimationError("The estimation was truncated."), 502, None),
    ],
    ids=[
        "unsupported-provider",
        "rate-limited",
        "timeout",
        "invalid-key",
        "no-credits",
        "incomplete",
    ],
)
def test_service_errors_mapped_to_http(api_client, service, error, status, retry_after):
    service(error)
    response = api_client.post(URL, json={**PARAMS, "description": VALID_TRANSCRIPTION})
    assert response.status_code == status
    assert response.json()["detail"] == str(error)
    assert response.headers.get("retry-after") == retry_after


@pytest.mark.parametrize(
    "broken",
    [
        lambda: Settings(
            _env_file=None,
            llm_provider="anthropic",
            openai_api_key=SecretStr("sk-proj-SECRET-VALUE-77"),
        ),
        lambda: Settings(
            _env_file=None,
            llm_provider="openai",
            openai_api_key=SecretStr("sk-proj-SECRET-VALUE-77"),
            llm_model="claude-haiku-4-5",
        ),
    ],
    ids=["missing-key", "model-provider-mismatch"],
)
def test_invalid_configuration_is_500_without_secrets(monkeypatch, service, broken):
    service()
    monkeypatch.setattr(est, "get_settings", broken)
    with TestClient(app) as client:
        response = client.post(URL, json={**PARAMS, "description": VALID_TRANSCRIPTION})
    assert response.status_code == 500
    assert response.json()["detail"].startswith("Service misconfigured:")
    assert "SECRET-VALUE" not in response.text and FAKE_ANTHROPIC_KEY not in response.text


def test_validation_reflects_the_evaluation(api_client, service):
    calls = service()  # RESULT.estimation is a bare title: an estimation missing most parts
    body = api_client.post(URL, json={**PARAMS, "description": VALID_TRANSCRIPTION}).json()
    validation = body["validation"]
    assert validation["is_estimation"] is True
    assert 0 <= validation["score"] < 1 and validation["issues"]
    assert set(validation["checks"]) == {
        "title",
        "sections",
        "task_table",
        "row_costs",
        "even_hours",
        "subtotal",
        "contingency",
        "total",
        "vat_note",
        "duration",
        "number_format",
    }
    assert calls


def test_validation_of_a_non_estimation_answer(api_client, service):
    refusal = EstimationResult(
        estimation="No puedo estimar esto porque no es una solicitud de proyecto de software o web.",
        model="claude-haiku-4-5",
        provider="anthropic",
        input_tokens=62,
        output_tokens=22,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
        estimated_cost_usd=0.0008,
        prompt_version="v3",
    )
    service(refusal)
    response = api_client.post(URL, json={**PARAMS, "description": VALID_TRANSCRIPTION})
    assert response.status_code == 200
    assert response.json()["validation"] == {
        "is_estimation": False,
        "score": None,
        "checks": {},
        "issues": [],
    }


# --------------------------------------------------------------------------- request options


def test_options_default_to_current_behavior(api_client, service):
    calls = service()
    body = api_client.post(URL, json={**PARAMS, "description": VALID_TRANSCRIPTION}).json()
    assert calls[0][2] == {
        "parameters": DEFAULT_PROMPT_PARAMETERS,
        "prompt_version": "v3",
        "use_examples": True,
        "evaluate": True,
        "provider": None,
        "model": None,
        "use_cache": True,
    }
    assert body["use_examples"] is True and body["validation"] is not None


def test_options_are_passed_and_echoed(api_client, service):
    calls = service()
    body = api_client.post(
        URL,
        json={
            **PARAMS,
            "description": VALID_TRANSCRIPTION,
            "use_examples": False,
            "evaluate": False,
            "provider": "anthropic",
            "model": " claude-haiku-5-5 ",
            "use_cache": False,
        },
    ).json()
    assert calls[0][2] == {
        "parameters": DEFAULT_PROMPT_PARAMETERS,
        "prompt_version": "v3",
        "use_examples": False,
        "evaluate": False,
        "provider": "anthropic",
        "model": "claude-haiku-5-5",
        "use_cache": False,
    }
    assert body["use_examples"] is False and body["validation"] is None


def test_blank_model_means_not_set(api_client, service):
    calls = service()
    api_client.post(URL, json={**PARAMS, "description": VALID_TRANSCRIPTION, "model": "   "})
    assert calls[0][2]["model"] is None


def test_disallowed_model_is_422(api_client, service):
    error = UnsupportedModelError("Model 'gpt-6-luna' belongs to the openai provider; ...")
    service(error)
    response = api_client.post(
        URL, json={**PARAMS, "description": VALID_TRANSCRIPTION, "model": "gpt-6-luna"}
    )
    assert response.status_code == 422 and response.json()["detail"] == str(error)


def test_openapi_documents_the_options(api_client):
    props = api_client.get("/openapi.json").json()["components"]["schemas"]["EstimationRequest"][
        "properties"
    ]
    assert props["use_examples"]["default"] is True and props["evaluate"]["default"] is True
    assert "model" in props and props["model"].get("default") is None
    assert "provider" in props and props["provider"].get("default") is None
    assert "openai" in json.dumps(props["provider"]) and "anthropic" in json.dumps(
        props["provider"]
    )


def test_provider_not_configured_is_422(api_client, service):
    error = ProviderNotConfiguredError(
        "Provider 'openai' is not available: OPENAI_API_KEY is not set; available providers: "
        "anthropic."
    )
    service(error)
    response = api_client.post(
        URL, json={**PARAMS, "description": VALID_TRANSCRIPTION, "provider": "openai"}
    )
    assert response.status_code == 422 and response.json()["detail"] == str(error)


def test_unknown_provider_rejected_by_the_schema(api_client, service):
    calls = service()
    response = api_client.post(
        URL, json={**PARAMS, "description": VALID_TRANSCRIPTION, "provider": "mistral"}
    )
    assert response.status_code == 422
    assert calls == []


# --------------------------------------------------------------------------- response cache


def test_cached_response_reports_the_saved_call(monkeypatch, fake_anthropic):
    """End to end through the real service, with an in-memory Redis."""
    from app.main import app
    from app.routers.estimations import settings_dependency
    from helpers import FAKE_REDIS_URL, anthropic_response, install_fake_redis, make_settings

    install_fake_redis(monkeypatch)
    fake_anthropic(anthropic_response("## Estimación: X\n\n### Desglose de tareas\n..."))
    settings = make_settings(redis_url=FAKE_REDIS_URL)
    app.dependency_overrides[settings_dependency] = lambda: settings
    try:
        with TestClient(app) as client:
            body = {**PARAMS, "description": VALID_TRANSCRIPTION}
            first = client.post(URL, json=body).json()
            second = client.post(URL, json=body).json()
            bypass = client.post(URL, json={**body, "use_cache": False}).json()
    finally:
        app.dependency_overrides.clear()

    assert first["cache"] == {"status": "miss"}
    assert first["llm_duration_ms"] >= 0 and first["first_token_ms"] is None
    assert second["cache"]["status"] == "hit"
    assert second["llm_duration_ms"] is None  # a hit makes no LLM call
    assert second["usage"] == {
        "input_tokens": 0,
        "output_tokens": 0,
        "cache_read_input_tokens": 0,
        "cache_creation_input_tokens": 0,
    }
    assert second["estimated_cost_usd"] == 0
    assert second["cache"]["saved_usage"] == first["usage"]
    assert second["cache"]["saved_cost_usd"] == first["estimated_cost_usd"]
    assert datetime.fromisoformat(second["cache"]["cached_at"]).utcoffset().total_seconds() == 0
    assert bypass["cache"] == {"status": "bypass"} and bypass["usage"] == first["usage"]


def test_openapi_documents_use_cache_and_cache(api_client):
    schemas = api_client.get("/openapi.json").json()["components"]["schemas"]
    assert schemas["EstimationRequest"]["properties"]["use_cache"]["default"] is True
    assert "cache" in schemas["EstimationResponse"]["required"]
    statuses = json.dumps(schemas["CacheInfo"])
    for status in ("hit", "miss", "bypass", "disabled", "unavailable"):
        assert status in statuses


# --------------------------------------------------------------------------- provider fallback


def test_fallback_in_the_response(monkeypatch, fake_anthropic, fake_openai):
    """End to end through the real service: Anthropic overloaded, OpenAI answers."""
    import litellm
    from pydantic import SecretStr

    from app.main import app
    from app.routers.estimations import settings_dependency
    from helpers import FAKE_OPENAI_KEY, make_settings, status_error

    fake_anthropic(status_error(litellm.APIError, 529))
    fake_openai()
    settings = make_settings(
        llm_providers=["anthropic", "openai"], openai_api_key=SecretStr(FAKE_OPENAI_KEY)
    )
    app.dependency_overrides[settings_dependency] = lambda: settings
    try:
        with TestClient(app) as client:
            body = client.post(URL, json={**PARAMS, "description": VALID_TRANSCRIPTION}).json()
    finally:
        app.dependency_overrides.clear()
    assert (body["provider"], body["model"]) == ("openai", "gpt-4o-mini")
    assert body["fallback"] == {
        "requested_provider": "anthropic",
        "requested_model": "claude-haiku-4-5",
        "reason": "server_error",
        "attempts": [
            {"provider": "anthropic", "model": "claude-haiku-4-5", "reason": "server_error"}
        ],
    }


def test_openapi_documents_the_fallback(api_client):
    schemas = api_client.get("/openapi.json").json()["components"]["schemas"]
    assert "fallback" in schemas["EstimationResponse"]["properties"]
    reasons = json.dumps(schemas["FallbackResponse"])
    for reason in ("rate_limited", "server_error", "timeout", "quota_exhausted", "auth_error"):
        assert reason in reasons


def test_gemini_provider_accepted(monkeypatch, fake_gemini):
    from helpers import FAKE_GEMINI_KEY, make_settings

    client = fake_gemini()
    settings = make_settings(gemini_api_key=SecretStr(FAKE_GEMINI_KEY))
    app.dependency_overrides[est.settings_dependency] = lambda: settings
    try:
        with TestClient(app) as http:
            response = http.post(
                URL, json={**PARAMS, "description": VALID_TRANSCRIPTION, "provider": "gemini"}
            )
    finally:
        app.dependency_overrides.clear()
    assert response.status_code == 200
    assert response.json()["provider"] == "gemini"
    assert client.calls[0]["model"] == "gemini/gemini-3.5-flash-lite"


# --------------------------------------------------------------------------- prompt parameters


@pytest.mark.parametrize("missing", ["project_type", "detail_level", "output_format"])
def test_prompt_parameter_required(api_client, service, missing):
    calls = service()
    body = {**PARAMS, "description": VALID_TRANSCRIPTION}
    del body[missing]
    response = api_client.post(URL, json=body)
    assert response.status_code == 422
    assert [e["loc"][-1] for e in response.json()["detail"]] == [missing]
    assert calls == []


def test_unknown_prompt_parameter_value_rejected(api_client, service):
    calls = service()
    body = {**PARAMS, "description": VALID_TRANSCRIPTION, "output_format": "pdf"}
    response = api_client.post(URL, json=body)
    assert response.status_code == 422
    [error] = response.json()["detail"]
    assert error["loc"][-1] == "output_format"
    assert "phases_table" in error["msg"] and "narrative" in error["msg"]
    assert calls == []


def test_old_field_name_rejected(api_client, service):
    calls = service()
    response = api_client.post(URL, json={**PARAMS, "transcription": VALID_TRANSCRIPTION})
    assert response.status_code == 422
    assert [e["loc"][-1] for e in response.json()["detail"]] == ["description"]
    assert calls == []


def test_parameters_passed_to_the_service_and_echoed(api_client, service):
    calls = service()
    chosen = {"project_type": "ecommerce", "detail_level": "summary", "output_format": "narrative"}
    body = api_client.post(URL, json={"description": VALID_TRANSCRIPTION, **chosen}).json()
    assert calls[0][2]["parameters"] == PromptParameters(
        ProjectType.ECOMMERCE, DetailLevel.SUMMARY, OutputFormat.NARRATIVE
    )
    assert {k: body[k] for k in chosen} == chosen and body["prompt_version"] == "v3"


def test_openapi_lists_the_prompt_parameters_as_required_enums(api_client):
    schemas = api_client.get("/openapi.json").json()["components"]["schemas"]
    request = schemas["EstimationRequest"]
    assert {"description", "project_type", "detail_level", "output_format"} <= set(
        request["required"]
    )
    assert "transcription" not in request["properties"]
    assert schemas["ProjectType"]["enum"] == [
        "mobile_app",
        "web_saas",
        "internal_tool",
        "data_pipeline",
        "website",
        "ecommerce",
    ]
    assert schemas["DetailLevel"]["enum"] == ["summary", "medium", "detailed"]
    assert schemas["OutputFormat"]["enum"] == ["phases_table", "line_items", "narrative"]


# --------------------------------------------------------------------------- prompt version


def test_prompt_version_query_passed_and_echoed(api_client, service):
    calls = service()
    body = api_client.post(
        f"{URL}?prompt_version=v2", json={**PARAMS, "description": VALID_TRANSCRIPTION}
    ).json()
    assert calls[0][2]["prompt_version"] == "v2" and body["prompt_version"] == "v2"


@pytest.mark.parametrize("version", ["v9", "../v1", "V3", "latest"])
def test_unknown_prompt_version_rejected(api_client, service, version):
    calls = service()
    response = api_client.post(
        URL,
        params={"prompt_version": version},
        json={**PARAMS, "description": VALID_TRANSCRIPTION},
    )
    assert response.status_code == 422 and "Available: v1, v2, v3" in response.json()["detail"]
    assert calls == []


def test_openapi_documents_the_prompt_version(api_client):
    operation = api_client.get("/openapi.json").json()["paths"][URL]["post"]
    [parameter] = [p for p in operation["parameters"] if p["name"] == "prompt_version"]
    assert parameter["in"] == "query" and parameter["schema"]["default"] == "v3"
