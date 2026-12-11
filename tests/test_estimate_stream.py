"""POST /api/v1/estimate/stream: SSE protocol, errors before and during the stream, parity with
POST /api/v1/estimate, client disconnect (spec: estimate-stream-endpoint)."""

import json
import logging
import socket
import threading
import time

import httpx
import litellm
import pytest
import uvicorn
from fastapi.testclient import TestClient
from pydantic import SecretStr

import app.routers.estimations as est
from app.main import app
from app.routers.estimations import settings_dependency
from app.schemas.estimation import EstimationResponse
from helpers import (
    FAKE_ANTHROPIC_KEY,
    FAKE_OPENAI_KEY,
    FAKE_REDIS_URL,
    PARAMS,
    FakeAnthropicStream,
    FakeOpenAIStream,
    anthropic_response,
    events,
    install_fake_redis,
    make_settings,
    openai_chunks,
    sse_events,
    status_error,
)

URL = "/api/v1/estimate/stream"
TRANSCRIPTION = "Necesitamos una web corporativa con blog, formulario y área de clientes."
DELTAS = ["## Estimación", ": Web corporativa\n\n", "| Tarea | Horas |\n|---|---|\n| Blog | 8 |"]


@pytest.fixture
def client_with():
    """`client_with(settings)`: a TestClient on the real app with those settings."""
    clients: list[TestClient] = []

    def make(settings) -> TestClient:
        app.dependency_overrides[settings_dependency] = lambda: settings
        client = TestClient(app)
        client.__enter__()
        clients.append(client)
        return client

    yield make
    for client in clients:
        client.__exit__(None, None, None)
    app.dependency_overrides.clear()


def stream(client: TestClient, body: dict, **kwargs) -> tuple[httpx.Response, list]:
    with client.stream("POST", URL, json=body, **kwargs) as response:
        if response.status_code == 200:
            return response, sse_events(response)
        response.read()
    return response, None


def tokens(found: list) -> str:
    return "".join(data["text"] for event, data in found if event == "token")


def both_keys(**overrides):
    return make_settings(openai_api_key=SecretStr(FAKE_OPENAI_KEY), **overrides)


# --------------------------------------------------------------------------- happy path


def test_streams_tokens_then_done(client_with, fake_anthropic):
    fake_anthropic(FakeAnthropicStream(DELTAS))
    response, found = stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/event-stream")
    assert [event for event, _ in found] == ["token", "token", "token", "done"]
    assert [data["text"] for _, data in found[:3]] == DELTAS


def test_done_carries_the_full_response(client_with, fake_anthropic):
    fake_anthropic(FakeAnthropicStream(DELTAS))
    _, found = stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    event, data = found[-1]
    done = EstimationResponse.model_validate(data)
    assert event == "done"
    assert done.estimation == tokens(found) == "".join(DELTAS)
    assert (done.provider, done.model) == ("anthropic", "claude-haiku-4-5")
    assert done.usage.output_tokens > 0 and done.estimated_cost_usd > 0
    assert done.cache.status == "disabled" and done.fallback is None
    assert done.validation is not None


def test_done_carries_the_stream_timings(client_with, fake_anthropic):
    fake_anthropic(FakeAnthropicStream(DELTAS))
    _, found = stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    done = found[-1][1]
    assert done["llm_duration_ms"] >= 0 and done["first_token_ms"] >= 0


def test_each_token_is_one_json_line(client_with, fake_anthropic):
    fake_anthropic(FakeAnthropicStream(DELTAS))
    client = client_with(make_settings())
    with client.stream("POST", URL, json={**PARAMS, "description": TRANSCRIPTION}) as response:
        lines = list(response.iter_lines())
    data_lines = [line for line in lines if line.startswith("data:")]
    assert len(data_lines) == len(DELTAS) + 1  # newlines in a delta never split its event


def test_options_passed_through(client_with, fake_openai):
    openai_client = fake_openai(FakeOpenAIStream(openai_chunks(DELTAS)))
    body = {
        **PARAMS,
        "description": TRANSCRIPTION,
        "use_examples": False,
        "evaluate": False,
        "provider": "openai",
    }
    _, found = stream(client_with(both_keys()), body)
    [call] = openai_client.calls
    assert call["model"] == "openai/gpt-4o-mini" and call["stream"] is True
    assert "<examples>" not in call["messages"][0]["content"]
    done = found[-1][1]
    assert done["provider"] == "openai" and done["use_examples"] is False
    assert done["validation"] is None


def test_cache_hit_is_streamed(client_with, fake_anthropic, monkeypatch):
    install_fake_redis(monkeypatch)
    anthropic_client = fake_anthropic(FakeAnthropicStream(DELTAS))
    client = client_with(make_settings(redis_url=FAKE_REDIS_URL))
    _, first = stream(client, {**PARAMS, "description": TRANSCRIPTION})
    _, second = stream(client, {**PARAMS, "description": TRANSCRIPTION})
    assert len(anthropic_client.calls) == 1
    assert first[-1][1]["cache"]["status"] == "miss"
    assert tokens(second) == "".join(DELTAS)
    assert second[-1][1]["cache"]["status"] == "hit"
    assert second[-1][1]["estimated_cost_usd"] == 0


# --------------------------------------------------------------------------- before the stream


@pytest.mark.parametrize(
    "body",
    [{}, {**PARAMS, "description": "   corta   "}],
    ids=["empty-body", "short-transcription"],
)
def test_validation_matches_the_non_streaming_route(client_with, fake_llm, body):
    client = client_with(make_settings())
    streamed = client.post(URL, json=body)
    plain = client.post("/api/v1/estimate", json=body)
    assert streamed.status_code == plain.status_code == 422
    assert streamed.json() == plain.json()
    assert fake_llm == {}  # no fake installed: any LLM call would have failed the test


def test_unsupported_model_is_an_http_error(client_with, fake_llm):
    client = client_with(make_settings())
    body = {**PARAMS, "description": TRANSCRIPTION, "model": "gpt-6-luna"}
    response, found = stream(client, body)
    assert response.status_code == 422 and found is None
    assert response.json() == client.post("/api/v1/estimate", json=body).json()
    assert "gpt-6-luna" in response.json()["detail"]


def test_unconfigured_provider_is_an_http_error(client_with, fake_llm):
    response, _ = stream(
        client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION, "provider": "openai"}
    )
    assert response.status_code == 422
    assert "OPENAI_API_KEY" in response.json()["detail"]
    assert FAKE_ANTHROPIC_KEY not in response.text


def test_retryable_failure_before_any_text_is_a_503(client_with, fake_anthropic):
    fake_anthropic(status_error(litellm.RateLimitError, 429))
    response, found = stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    assert response.status_code == 503 and found is None
    assert response.headers["Retry-After"] == "30"
    assert response.json()["detail"]


def test_incomplete_estimation_without_text_is_a_502(client_with, fake_anthropic):
    fake_anthropic(FakeAnthropicStream([], anthropic_response("")))
    response, _ = stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    assert response.status_code == 502


def test_fallback_before_any_text(client_with, fake_anthropic, fake_openai):
    fake_anthropic(status_error(litellm.InternalServerError, 500))
    fake_openai(FakeOpenAIStream(openai_chunks(DELTAS)))
    settings = both_keys(llm_providers=["anthropic", "openai"])
    response, found = stream(client_with(settings), {**PARAMS, "description": TRANSCRIPTION})
    assert response.status_code == 200
    assert tokens(found) == "".join(DELTAS)
    done = found[-1][1]
    assert done["provider"] == "openai"
    assert done["fallback"]["requested_provider"] == "anthropic"
    assert done["fallback"]["reason"] == "server_error"


# --------------------------------------------------------------------------- during the stream


def test_failure_partway_is_an_error_event(client_with, fake_anthropic):
    error = status_error(litellm.InternalServerError, 500)
    fake_anthropic(FakeAnthropicStream(DELTAS, error=error, error_after=2))
    response, found = stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    assert response.status_code == 200
    assert [event for event, _ in found] == ["token", "token", "error"]
    data = found[-1][1]
    assert data["status_code"] == 503 and data["retryable"] is True
    assert data["reason"] == "server_error" and data["detail"]
    assert FAKE_ANTHROPIC_KEY not in json.dumps(found)


def test_truncated_estimation_is_an_incomplete_error_event(client_with, fake_anthropic):
    truncated = anthropic_response("".join(DELTAS), stop_reason="max_tokens")
    fake_anthropic(FakeAnthropicStream(DELTAS, truncated))
    _, found = stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    assert [event for event, _ in found] == ["token", "token", "token", "error"]
    assert found[-1][1] == {
        "status_code": 502,
        "detail": found[-1][1]["detail"],
        "retryable": False,
        "reason": "incomplete",
    }


def test_unexpected_failure_is_a_generic_error_event(
    client_with, fake_anthropic, monkeypatch, caplog
):
    def boom(cls, result):
        raise RuntimeError("secret internal detail")

    monkeypatch.setattr(est.EstimationResponse, "from_result", classmethod(boom))
    fake_anthropic(FakeAnthropicStream(DELTAS))
    with caplog.at_level(logging.INFO, logger="app"):
        _, found = stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    assert found[-1] == (
        "error",
        {
            "status_code": 500,
            "detail": "Internal server error",
            "retryable": False,
            "reason": "internal",
        },
    )
    assert "secret internal detail" not in json.dumps(found)
    [failed] = events(caplog, "estimation_failed")
    assert failed["status_code"] == 500 and failed["streamed"] is True
    assert failed["error_type"] == "RuntimeError"
    record = next(r for r in caplog.records if r.msg is failed)
    assert record.exc_info is not None  # logged with its traceback


def test_nothing_after_the_terminal_event(client_with, fake_anthropic):
    fake_anthropic(FakeAnthropicStream(DELTAS))
    _, found = stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    assert [event for event, _ in found].count("done") == 1
    assert found[-1][0] == "done"


# --------------------------------------------------------------------------- logging


def test_error_event_logged_as_streamed(client_with, fake_anthropic, caplog):
    error = status_error(litellm.InternalServerError, 500)
    fake_anthropic(FakeAnthropicStream(DELTAS, error=error, error_after=1))
    with caplog.at_level(logging.INFO, logger="app"):
        stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    [failed] = events(caplog, "estimation_failed")
    assert failed["streamed"] is True and failed["status_code"] == 503


def test_http_error_logged_as_not_streamed(client_with, fake_anthropic, caplog):
    fake_anthropic(status_error(litellm.RateLimitError, 429))
    with caplog.at_level(logging.INFO, logger="app"):
        stream(client_with(make_settings()), {**PARAMS, "description": TRANSCRIPTION})
    [failed] = events(caplog, "estimation_failed")
    assert failed["streamed"] is False and failed["status_code"] == 503


def test_request_id_on_the_stream_events(client_with, fake_anthropic, caplog):
    fake_anthropic(FakeAnthropicStream(DELTAS))
    with caplog.at_level(logging.INFO, logger="app"):
        response, _ = stream(
            client_with(make_settings()),
            {**PARAMS, "description": TRANSCRIPTION},
            headers={"X-Request-ID": "abc-123"},
        )
    assert response.headers["X-Request-ID"] == "abc-123"
    [generated] = events(caplog, "estimation_generated")
    assert generated["request_id"] == "abc-123"
    assert TRANSCRIPTION not in caplog.text


def test_route_in_openapi(client_with):
    schema = client_with(make_settings()).get("/openapi.json").json()
    operation = schema["paths"][URL]["post"]
    assert operation["summary"]
    assert "text/event-stream" in operation["responses"]["200"]["content"]
    assert {"422", "500", "501", "502", "503"} <= set(operation["responses"])


# --------------------------------------------------------------------------- disconnect


class SlowStream(FakeAnthropicStream):
    """An Anthropic stream that sends a delta every 0.1 s, so a client can leave midway."""

    def __iter__(self):
        for chunk in super().__iter__():
            time.sleep(0.1)
            yield chunk


def _free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def live_server():
    """The real app on uvicorn in a background thread: TestClient never sends
    `http.disconnect` when a client stops reading, a real connection does."""
    port = _free_port()
    server = uvicorn.Server(
        uvicorn.Config(app, host="127.0.0.1", port=port, log_config=None, lifespan="on")
    )
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    deadline = time.monotonic() + 10
    while not server.started:
        assert time.monotonic() < deadline, "uvicorn did not start"
        time.sleep(0.05)
    yield f"http://127.0.0.1:{port}"
    server.should_exit = True
    thread.join(10)
    app.dependency_overrides.clear()


def _wait_for(condition, timeout: float = 5.0) -> bool:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if condition():
            return True
        time.sleep(0.05)
    return condition()


def test_client_disconnect_closes_the_provider_stream(
    live_server, fake_anthropic, monkeypatch, caplog
):
    install_fake_redis(monkeypatch)
    settings = make_settings(redis_url=FAKE_REDIS_URL)
    app.dependency_overrides[settings_dependency] = lambda: settings
    slow = SlowStream([f"delta {i} " for i in range(100)])
    fake_anthropic(slow)

    with caplog.at_level(logging.INFO, logger="app"):
        received = 0
        with httpx.stream(
            "POST", f"{live_server}{URL}", json={**PARAMS, "description": TRANSCRIPTION}, timeout=10
        ) as response:
            assert response.status_code == 200
            for line in response.iter_lines():
                if line.startswith("event: token"):
                    received += 1
                    if received == 3:
                        break  # the client leaves, like the chat stopping a run
        assert _wait_for(lambda: slow.closed), "the provider stream was not closed"
        assert _wait_for(lambda: len(events(caplog, "estimation_cancelled")) == 1)

    assert events(caplog, "cache_stored") == []
    assert events(caplog, "estimation_generated") == []


def test_done_echoes_the_prompt_parameters(client_with, fake_anthropic):
    fake_anthropic(FakeAnthropicStream(DELTAS))
    chosen = {"project_type": "website", "detail_level": "medium", "output_format": "phases_table"}
    _, found = stream(client_with(make_settings()), {"description": TRANSCRIPTION, **chosen})
    done = found[-1][1]
    assert {k: done[k] for k in chosen} == chosen and done["prompt_version"] == "v3"


def test_stream_requires_the_prompt_parameters(client_with, fake_llm):
    response, _ = stream(client_with(make_settings()), {"description": TRANSCRIPTION})
    assert response.status_code == 422
    assert sorted(e["loc"][-1] for e in response.json()["detail"]) == [
        "detail_level",
        "output_format",
        "project_type",
    ]


def test_stream_with_another_prompt_version(client_with, fake_anthropic):
    client = fake_anthropic(FakeAnthropicStream(DELTAS))
    _, found = stream(
        client_with(make_settings()),
        {**PARAMS, "description": TRANSCRIPTION},
        params={"prompt_version": "v1"},
    )
    assert found[-1][1]["prompt_version"] == "v1"
    assert "<transcription>" in client.calls[0]["messages"][1]["content"]


def test_stream_rejects_an_unknown_prompt_version(client_with, fake_llm):
    response, _ = stream(
        client_with(make_settings()),
        {**PARAMS, "description": TRANSCRIPTION},
        params={"prompt_version": "v9"},
    )
    assert response.status_code == 422
