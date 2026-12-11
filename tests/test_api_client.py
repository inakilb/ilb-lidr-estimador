"""api_client: the chat's settings and HTTP client of the API (spec: streamlit-chat, API client)."""

import json

import httpx
import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError

import api_client
from api_client import ApiError, ApiUnavailable, ChatSettings, EstimatorClient, sse_events
from helpers import FAKE_ANTHROPIC_KEY

BASE = "http://api.test"
DONE = {"estimation": "## Estimación: X", "model": "claude-haiku-4-5", "provider": "anthropic"}


def sse(*events: tuple[str, object], comment: bool = False) -> str:
    body = ": ping\r\n\r\n" if comment else ""
    for event, data in events:
        body += f"event: {event}\r\ndata: {json.dumps(data)}\r\n\r\n"
    return body


def client_for(handler) -> EstimatorClient:
    return EstimatorClient(httpx.Client(base_url=BASE, transport=httpx.MockTransport(handler)))


def answering(status: int = 200, text: str = "", json_body=None, seen: list | None = None):
    def handler(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if json_body is not None:
            return httpx.Response(status, json=json_body)
        return httpx.Response(status, text=text, headers={"content-type": "text/event-stream"})

    return handler


# --------------------------------------------------------------------------- settings


def test_settings_defaults():
    settings = ChatSettings(_env_file=None)
    assert settings.estimator_api_base_url == "http://localhost:8000"
    assert (settings.app_env, settings.log_level) == ("development", "DEBUG")


@pytest.mark.parametrize(
    ("value", "expected"),
    [("http://api:8000/", "http://api:8000"), (" https://estimador.example.com ", None)],
)
def test_settings_base_url_normalised(value, expected):
    url = ChatSettings(_env_file=None, estimator_api_base_url=value).estimator_api_base_url
    assert url == (expected or value.strip())


@pytest.mark.parametrize("value", ["localhost:8000", "ftp://api", "http://api:8000/v1", "http://"])
def test_settings_reject_bad_urls(value):
    with pytest.raises(ValidationError) as error:
        ChatSettings(_env_file=None, estimator_api_base_url=value)
    assert value not in str(error.value)  # the rejected value is never echoed


def test_settings_ignore_api_keys(tmp_path):
    env = tmp_path / ".env"
    env.write_text(
        f"ANTHROPIC_API_KEY={FAKE_ANTHROPIC_KEY}\nESTIMATOR_API_BASE_URL=http://api:9000\n"
        "LOG_LEVEL=info\nREDIS_PASSWORD=secret\n"
    )
    settings = ChatSettings(_env_file=env)
    assert settings.estimator_api_base_url == "http://api:9000" and settings.log_level == "INFO"
    assert FAKE_ANTHROPIC_KEY not in repr(settings.model_dump())
    assert set(ChatSettings.model_fields) == {"estimator_api_base_url", "app_env", "log_level"}


def test_make_http_client_uses_the_base_url():
    settings = ChatSettings(_env_file=None, estimator_api_base_url="http://api:9000")
    with api_client.make_http_client(settings) as http:
        assert str(http.base_url) == "http://api:9000"


# --------------------------------------------------------------------------- SSE parser


def test_parser_skips_comments_and_keeps_newlines():
    lines = sse(("token", {"text": "| a |\n|---|\n"}), ("done", DONE), comment=True).splitlines()
    assert list(sse_events(lines)) == [("token", {"text": "| a |\n|---|\n"}), ("done", DONE)]


def test_parser_joins_multi_line_data():
    lines = ["event: token", 'data: {"text":', 'data: "x"}', ""]
    assert list(sse_events(lines)) == [("token", {"text": "x"})]


# --------------------------------------------------------------------------- stream


def test_tokens_then_result():
    seen: list[httpx.Request] = []
    client = client_for(
        answering(
            text=sse(("token", {"text": "a"}), ("token", {"text": "b"}), ("done", DONE)), seen=seen
        )
    )
    stream = client.stream_estimation("texto", {"provider": None, "model": "m", "evaluate": False})
    assert list(stream) == ["a", "b"]
    assert stream.result == DONE
    [request] = seen
    assert request.url.path == "/api/v1/estimate/stream"
    assert json.loads(request.content) == {
        "description": "texto",
        "model": "m",
        "evaluate": False,
    }
    assert request.headers["X-Request-ID"] == stream.request_id


def test_each_stream_gets_its_own_request_id():
    client = client_for(answering(text=sse(("done", DONE))))
    first, second = client.stream_estimation("t", {}), client.stream_estimation("t", {})
    assert first.request_id != second.request_id


def test_http_error_before_the_stream():
    client = client_for(answering(503, json_body={"detail": "LLM API overloaded"}))
    stream = client.stream_estimation("t", {})
    with pytest.raises(ApiError) as error:
        next(iter(stream))
    assert (error.value.status_code, error.value.detail) == (503, "LLM API overloaded")
    assert error.value.retryable is True and stream.result is None


def test_validation_error_keeps_the_list():
    detail = [{"type": "string_too_long", "loc": ["body", "transcription"], "msg": "too long"}]
    client = client_for(answering(422, json_body={"detail": detail}))
    with pytest.raises(ApiError) as error:
        list(client.stream_estimation("t", {}))
    assert error.value.status_code == 422 and error.value.detail == detail
    assert error.value.retryable is False


def test_error_event_after_text():
    failure = {
        "status_code": 502,
        "detail": "truncated",
        "retryable": False,
        "reason": "incomplete",
    }
    client = client_for(
        answering(text=sse(("token", {"text": "a"}), ("token", {"text": "b"}), ("error", failure)))
    )
    stream = client.stream_estimation("t", {})
    iterator = iter(stream)
    assert [next(iterator), next(iterator)] == ["a", "b"]
    with pytest.raises(ApiError) as error:
        next(iterator)
    assert (error.value.status_code, error.value.reason) == (502, "incomplete")
    assert error.value.detail == "truncated"


def test_stream_ending_without_done_is_an_error():
    client = client_for(answering(text=sse(("token", {"text": "a"}))))
    with pytest.raises(ApiError) as error:
        list(client.stream_estimation("t", {}))
    assert error.value.reason == "internal"


@pytest.mark.parametrize(
    "failure",
    [httpx.ConnectError("refused"), httpx.ReadTimeout("slow")],
    ids=["connection", "timeout"],
)
def test_unreachable_api(failure):
    def handler(request):
        raise failure

    client = client_for(handler)
    with pytest.raises(ApiUnavailable) as error:
        list(client.stream_estimation("t", {}))
    assert error.value.base_url == BASE and BASE in str(error.value)
    with pytest.raises(ApiUnavailable):
        client.config()


def test_closing_the_stream_closes_the_response():
    responses: list[httpx.Response] = []

    def handler(request):
        body = sse(*[("token", {"text": f"d{i}"}) for i in range(5)], ("done", DONE))
        response = httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
        responses.append(response)
        return response

    stream = client_for(handler).stream_estimation("t", {})
    iterator = iter(stream)
    assert next(iterator) == "d0"
    stream.close()
    assert responses[0].is_closed and stream.result is None


# --------------------------------------------------------------------------- against the app


@pytest.fixture
def app_client(monkeypatch):
    from app.main import app

    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_KEY)
    return EstimatorClient(TestClient(app))


def test_config_and_context_from_the_app(app_client):
    from app.services.llm_service import build_system_prompt

    config = app_client.config()
    assert config["provider"] == "anthropic" and config["providers"][0]["name"] == "anthropic"
    context = app_client.context()
    assert context["system_prompts"]["with_examples"] == build_system_prompt(True)


def test_context_sends_the_prompt_parameters():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"system_prompts": {}, "examples": []})

    client = client_for(handler)
    client.context(
        {"project_type": "ecommerce", "detail_level": None, "output_format": "narrative"}
    )
    client.context()
    assert dict(seen[0].url.params) == {"project_type": "ecommerce", "output_format": "narrative"}
    assert dict(seen[1].url.params) == {}


def test_misconfigured_app_is_an_api_error(monkeypatch):
    from app.main import app

    client = EstimatorClient(TestClient(app))  # no key in the environment
    with pytest.raises(ApiError) as error:
        client.config()
    assert error.value.status_code == 500 and "ANTHROPIC_API_KEY" in error.value.detail


def test_prompt_version_sent_as_a_query_parameter():
    seen: list[httpx.Request] = []
    client = client_for(answering(text=sse(("done", DONE)), seen=seen))
    stream = client.stream_estimation("texto", {"prompt_version": "v2", "model": None})
    list(stream)
    [request] = seen
    assert request.url.params["prompt_version"] == "v2"
    assert json.loads(request.content) == {"description": "texto"}


def test_context_passes_the_prompt_version():
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"system_prompts": {}, "examples": []})

    client_for(handler).context({"prompt_version": "v1", "project_type": "website"})
    assert dict(seen[0].url.params) == {"prompt_version": "v1", "project_type": "website"}
