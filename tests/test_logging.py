"""Structured logging (spec: structured-logging): format, levels, request ID, events, secrecy."""

import io
import json
import logging
import re
import uuid
from types import SimpleNamespace

import anthropic
import httpx2
import pytest
import structlog
from fastapi.testclient import TestClient

import app.routers.estimations as est
from app import logging_config
from app.logging_config import configure_logging, get_logger
from app.main import app
from app.services import llm_service as svc
from helpers import (
    FAKE_ANTHROPIC_KEY,
    FakeAnthropicStream,
    FakeOpenAIStream,
    anthropic_response,
    events,
    make_openai_settings,
    make_settings,
    openai_chunks,
    openai_response,
    status_error,
)

URL = "/api/v1/estimate"
TRANSCRIPTION = "Cliente Zorzal-7781 quiere una tienda online de quesos con envíos a domicilio."
BASE_KEYS = {"timestamp", "level", "logger", "event"}
GENERATED_KEYS = {
    "provider",
    "model",
    "model_snapshot",
    "provider_request_id",
    "stop_reason",
    "use_examples",
    "streamed",
    "transcription_chars",
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
    "cost_usd",
    "llm_duration_ms",
    "first_token_ms",
}
CANCELLED_KEYS = {
    "provider",
    "model",
    "model_snapshot",
    "provider_request_id",
    "use_examples",
    "transcription_chars",
    "output_chars",
    "first_token_ms",
    "llm_duration_ms",
    "input_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
    "output_tokens",
    "cost_usd_known",
}


def json_lines(buffer: io.StringIO) -> list[dict]:
    return [json.loads(line) for line in buffer.getvalue().splitlines() if line.strip()]


@pytest.fixture
def json_logs():
    """Configure production (JSON) logging at DEBUG into a buffer and return the buffer."""
    buffer = io.StringIO()
    configure_logging("production", "DEBUG", stream=buffer)
    return buffer


# --------------------------------------------------------------------------- renderers


def test_production_renders_one_json_object_per_line(json_logs):
    get_logger("app.test").info("something_happened", answer=42)
    [line] = json_lines(json_logs)
    assert BASE_KEYS <= line.keys()
    assert (line["event"], line["level"], line["logger"], line["answer"]) == (
        "something_happened",
        "info",
        "app.test",
        42,
    )
    assert line["timestamp"].endswith("Z")  # ISO 8601, UTC


def test_development_renders_console_lines():
    buffer = io.StringIO()
    configure_logging("development", "INFO", stream=buffer)
    get_logger("app.test").info("something_happened", answer=42)
    output = buffer.getvalue()
    assert "something_happened" in output and "answer=42" in output and "[app.test]" in output
    assert "\x1b[" not in output  # no colours when the stream is not a TTY
    with pytest.raises(json.JSONDecodeError):
        json.loads(output.splitlines()[0])


def test_exception_traceback_is_rendered(json_logs):
    try:
        raise RuntimeError("kaboom")
    except RuntimeError:
        get_logger("app.test").exception("it_failed")
    [line] = json_lines(json_logs)
    assert "Traceback" in line["exception"] and "RuntimeError: kaboom" in line["exception"]


# --------------------------------------------------------------------------- stdlib loggers and levels


def test_third_party_log_uses_the_same_format(json_logs):
    logging.getLogger("uvicorn.error").warning("Something %s happened", "odd")
    [line] = json_lines(json_logs)
    assert BASE_KEYS <= line.keys()
    assert (line["event"], line["logger"], line["level"]) == (
        "Something odd happened",
        "uvicorn.error",
        "warning",
    )


def test_levels_app_follows_log_level_and_sdks_stay_quiet(json_logs):
    assert logging.getLogger("app").getEffectiveLevel() == logging.DEBUG
    for name in ("anthropic", "openai", "httpx2", "anthropic._client", "httpx2._client"):
        assert logging.getLogger(name).getEffectiveLevel() == logging.WARNING, name
    for name in logging_config.RETRY_LOGGERS:
        assert logging.getLogger(name).getEffectiveLevel() == logging.INFO
    logging.getLogger("anthropic").info("noise")
    logging.getLogger("httpx2").info("HTTP Request: POST ...")
    get_logger("app.test").debug("kept")
    assert [line["event"] for line in json_lines(json_logs)] == ["kept"]


def test_configured_level_applied():
    configure_logging("development", "WARNING", stream=io.StringIO())
    assert logging.getLogger("app").getEffectiveLevel() == logging.WARNING


def test_configuration_is_idempotent():
    first, second = io.StringIO(), io.StringIO()
    configure_logging("production", "INFO", stream=first)
    configure_logging("production", "INFO", stream=second)
    handlers = [
        h for h in logging.getLogger().handlers if isinstance(h, logging_config._AppHandler)
    ]
    assert len(handlers) == 1
    get_logger("app.test").info("once")
    assert first.getvalue() == "" and len(json_lines(second)) == 1


def test_uvicorn_loggers_routed_and_access_log_disabled():
    configure_logging("production", "INFO", stream=io.StringIO())
    for name in logging_config.UVICORN_LOGGERS:
        assert logging.getLogger(name).propagate and not logging.getLogger(name).handlers
    assert logging.getLogger(logging_config.UVICORN_ACCESS_LOGGER).disabled


def test_real_sdk_retry_is_visible_with_the_request_id(json_logs, monkeypatch):
    """A real Anthropic client gets a 529, retries (logged at INFO by the SDK), then succeeds."""
    monkeypatch.setattr("anthropic._base_client.time.sleep", lambda seconds: None)
    answers = iter(
        [
            httpx2.Response(529, json={"type": "error", "error": {"type": "overloaded_error"}}),
            httpx2.Response(
                200,
                json={
                    "id": "msg_1",
                    "type": "message",
                    "role": "assistant",
                    "model": "claude-haiku-4-5",
                    "content": [{"type": "text", "text": "ok"}],
                    "stop_reason": "end_turn",
                    "usage": {"input_tokens": 1, "output_tokens": 1},
                },
            ),
        ]
    )
    client = anthropic.Anthropic(
        api_key="sk-ant-test",
        max_retries=1,
        http_client=httpx2.Client(transport=httpx2.MockTransport(lambda request: next(answers))),
    )
    structlog.contextvars.bind_contextvars(request_id="req-retry-1")
    client.messages.create(
        model="claude-haiku-4-5", max_tokens=10, messages=[{"role": "user", "content": "hi"}]
    )
    retries = [line for line in json_lines(json_logs) if line["event"].startswith("Retrying")]
    assert len(retries) == 1
    assert retries[0]["logger"] == "anthropic._base_client" and retries[0]["level"] == "info"
    assert retries[0]["request_id"] == "req-retry-1"


# --------------------------------------------------------------------------- request ID


@pytest.fixture
def fake_service(monkeypatch):
    def install(behavior=None):
        def fake(transcription, settings, **options):
            if isinstance(behavior, BaseException):
                raise behavior
            get_logger("app.services.llm_service").info("inside_the_service")
            return svc.EstimationResult(
                estimation="## Estimación: X",
                model="claude-haiku-4-5",
                provider="anthropic",
                input_tokens=1,
                output_tokens=1,
                cache_read_input_tokens=0,
                cache_creation_input_tokens=0,
                estimated_cost_usd=0.0,
            )

        monkeypatch.setattr(est, "generate_estimation", fake)

    return install


def test_generated_request_id_in_header_and_events(api_client, fake_service, caplog):
    fake_service()
    with caplog.at_level(logging.INFO, logger="app"):
        response = api_client.post(URL, json={"transcription": TRANSCRIPTION})
    request_id = response.headers["X-Request-ID"]
    assert uuid.UUID(request_id).version == 4
    [inside] = events(caplog, "inside_the_service")
    [completed] = events(caplog, "request_completed")
    assert inside["request_id"] == completed["request_id"] == request_id
    assert completed["method"] == "POST" and completed["path"] == URL
    assert completed["status_code"] == 200 and completed["duration_ms"] >= 0


def test_safe_request_id_is_propagated(api_client, caplog):
    with caplog.at_level(logging.INFO, logger="app"):
        response = api_client.get("/health", headers={"X-Request-ID": "abc-123"})
    assert response.headers["X-Request-ID"] == "abc-123"
    assert events(caplog, "request_completed")[0]["request_id"] == "abc-123"


@pytest.mark.parametrize(
    "incoming",
    ["with space", "line\nbreak-forged", "x" * 65, "", "ñandú", "a;b"],
    ids=["space", "newline", "too-long", "empty", "non-ascii", "semicolon"],
)
def test_unsafe_request_id_is_replaced(incoming):
    from app.middleware import resolve_request_id

    replaced = resolve_request_id(incoming)
    assert replaced != incoming and uuid.UUID(replaced).version == 4


def test_unsafe_header_replaced_end_to_end(api_client):
    response = api_client.get("/health", headers={"X-Request-ID": "a" * 65})
    assert uuid.UUID(response.headers["X-Request-ID"]).version == 4


def test_request_id_on_error_responses(api_client, caplog):
    with caplog.at_level(logging.INFO, logger="app"):
        response = api_client.post(URL, json={"transcription": "short"})
    assert response.status_code == 422 and "X-Request-ID" in response.headers
    assert events(caplog, "request_completed")[0]["status_code"] == 422


def test_unhandled_exception_logged_once_with_generic_500(api_client, fake_service, caplog):
    fake_service(RuntimeError("internal detail: /srv/secret/path"))
    with caplog.at_level(logging.INFO, logger="app"):
        response = api_client.post(URL, json={"transcription": TRANSCRIPTION})
    assert response.status_code == 500
    assert response.json() == {"detail": "Internal server error."}
    request_id = response.headers["X-Request-ID"]
    [error] = events(caplog, "unhandled_exception")
    assert error["level"] == "error" and error["request_id"] == request_id
    assert (error["method"], error["path"]) == ("POST", URL)
    record = next(r for r in caplog.records if r.msg is error)
    assert record.exc_info and record.exc_info[0] is RuntimeError  # traceback kept
    [completed] = events(caplog, "request_completed")
    assert completed["status_code"] == 500 and completed["request_id"] == request_id


def test_contextvars_cleared_after_the_request(api_client):
    api_client.get("/health")
    assert structlog.contextvars.get_contextvars() == {}


# --------------------------------------------------------------------------- service events


def test_estimation_generated_has_every_field(fake_anthropic, caplog):
    fake_anthropic()
    with caplog.at_level(logging.DEBUG, logger="app"):
        svc.generate_estimation(TRANSCRIPTION, make_settings())
    [started] = events(caplog, "llm_request_started")
    assert started["level"] == "debug" and started["transcription_chars"] == len(TRANSCRIPTION)
    [generated] = events(caplog, "estimation_generated")
    assert GENERATED_KEYS <= generated.keys() and generated["level"] == "info"
    assert generated["model_snapshot"] == "snapshot"
    assert generated["provider_request_id"] == "req_test"
    assert generated["stop_reason"] == "end_turn"
    assert generated["cache_read_input_tokens"] == 6400 and generated["cost_usd"] > 0
    assert generated["llm_duration_ms"] >= 0
    assert events(caplog, "estimation_evaluated")


def test_openai_estimation_generated_fields(fake_openai, caplog):
    fake_openai()
    with caplog.at_level(logging.INFO, logger="app"):
        svc.generate_estimation(TRANSCRIPTION, make_openai_settings())
    [generated] = events(caplog, "estimation_generated")
    assert GENERATED_KEYS <= generated.keys()
    assert (generated["provider_request_id"], generated["model_snapshot"]) == (
        "chatcmpl_test",
        "gpt-snapshot",
    )
    assert generated["stop_reason"] == "stop"


@pytest.mark.parametrize(
    ("install", "settings", "response", "reason"),
    [
        (
            "fake_anthropic",
            make_settings,
            anthropic_response(stop_reason="max_tokens"),
            "truncated",
        ),
        (
            "fake_anthropic",
            make_settings,
            anthropic_response(stop_reason="refusal", stop_details=SimpleNamespace(category="x")),
            "refused",
        ),
        ("fake_anthropic", make_settings, anthropic_response(text="  "), "empty"),
        ("fake_openai", make_openai_settings, openai_response(finish_reason="length"), "truncated"),
        (
            "fake_openai",
            make_openai_settings,
            openai_response(content=None, refusal="no"),
            "refused",
        ),
    ],
    ids=[
        "anthropic-truncated",
        "anthropic-refused",
        "anthropic-empty",
        "openai-truncated",
        "openai-refused",
    ],
)
def test_incomplete_answer_logs_its_cost(request, install, settings, response, reason, caplog):
    request.getfixturevalue(install)(response)
    with caplog.at_level(logging.INFO, logger="app"), pytest.raises(svc.IncompleteEstimationError):
        svc.generate_estimation(TRANSCRIPTION, settings())
    [incomplete] = events(caplog, "estimation_incomplete")
    assert incomplete["level"] == "warning" and incomplete["reason"] == reason
    assert GENERATED_KEYS <= incomplete.keys() and incomplete["cost_usd"] > 0
    assert not events(caplog, "estimation_generated")


def test_provider_failure_logged_once_each_layer(api_client, fake_anthropic, caplog):
    fake_anthropic(status_error(anthropic.RateLimitError, 429, headers={"retry-after": "30"}))
    with caplog.at_level(logging.INFO, logger="app"):
        response = api_client.post(URL, json={"transcription": TRANSCRIPTION})
    assert response.status_code == 503
    [failed] = events(caplog, "llm_request_failed")
    assert failed["level"] == "warning" and failed["provider"] == "anthropic"
    assert (failed["upstream_status"], failed["retry_after"]) == (429, "30")
    assert failed["error_type"] == "LLMUpstreamError" and failed["retryable"] is True
    assert "rate limited" in failed["error"] and failed["llm_duration_ms"] >= 0
    [mapped] = events(caplog, "estimation_failed")
    assert (mapped["status_code"], mapped["error_type"]) == (503, "LLMUpstreamError")
    assert "error" not in mapped  # the service already described it
    assert failed["request_id"] == mapped["request_id"] == response.headers["X-Request-ID"]


def test_errors_not_logged_by_the_service_keep_their_message(api_client, caplog):
    with caplog.at_level(logging.INFO, logger="app"):
        api_client.post(URL, json={"transcription": TRANSCRIPTION, "model": "gpt-6-luna"})
    [mapped] = events(caplog, "estimation_failed")
    assert mapped["status_code"] == 422 and mapped["error_type"] == "UnsupportedModelError"
    assert "gpt-6-luna" in mapped["error"]


def test_app_started_and_stopped(monkeypatch, caplog):
    from app import main

    monkeypatch.setattr(main, "get_settings", lambda: make_settings(log_level="INFO"))
    with caplog.at_level(logging.INFO, logger="app"), TestClient(app):
        [started] = events(caplog, "app_started")
    assert {"version", "environment", "provider", "model", "log_level"} <= started.keys()
    assert started["provider"] == "anthropic"
    assert len(events(caplog, "app_stopped")) == 1


# --------------------------------------------------------------------------- streamed calls

DELTAS = ["## Estimación", ": Tienda", " online\n\n### Desglose de tareas\n..."]


def test_generated_event_marks_non_streamed_calls(fake_anthropic, caplog):
    fake_anthropic()
    with caplog.at_level(logging.INFO, logger="app"):
        svc.generate_estimation(TRANSCRIPTION, make_settings())
    [generated] = events(caplog, "estimation_generated")
    assert generated["streamed"] is False and generated["first_token_ms"] is None


@pytest.mark.parametrize("provider", ["anthropic", "openai"])
def test_generated_event_of_a_streamed_call(fake_anthropic, fake_openai, caplog, provider):
    if provider == "anthropic":
        fake_anthropic(FakeAnthropicStream(DELTAS))
        settings = make_settings()
    else:
        fake_openai(FakeOpenAIStream(openai_chunks(DELTAS)))
        settings = make_openai_settings()
    with caplog.at_level(logging.DEBUG, logger="app"):
        list(svc.stream_estimation(TRANSCRIPTION, settings))
    [started] = events(caplog, "llm_request_started")
    assert started["streamed"] is True
    [generated] = events(caplog, "estimation_generated")
    assert GENERATED_KEYS <= generated.keys()
    assert generated["streamed"] is True
    assert 0 <= generated["first_token_ms"] <= generated["llm_duration_ms"]
    assert generated["provider_request_id"] in {"req_stream", "chatcmpl_stream"}


def test_cancelled_anthropic_stream_logs_known_usage(fake_anthropic, caplog):
    final = anthropic_response("".join(DELTAS), input_tokens=300, cache_read=6400, cache_write=0)
    fake_anthropic(FakeAnthropicStream(DELTAS, final))
    with caplog.at_level(logging.INFO, logger="app"):
        stream = svc.stream_estimation(TRANSCRIPTION, make_settings())
        next(stream)
        stream.close()
    [cancelled] = events(caplog, "estimation_cancelled")
    assert CANCELLED_KEYS <= cancelled.keys() and cancelled["level"] == "warning"
    assert (cancelled["provider_request_id"], cancelled["model_snapshot"]) == (
        "req_stream",
        "snapshot",
    )
    assert cancelled["input_tokens"] == 300 and cancelled["cache_read_input_tokens"] == 6400
    assert cancelled["output_tokens"] is None
    input_cost = svc.estimate_cost_usd(
        "claude-haiku-4-5",
        input_tokens=300,
        output_tokens=0,
        cache_read_input_tokens=6400,
        cache_creation_input_tokens=0,
    )
    assert cancelled["cost_usd_known"] == input_cost > 0
    assert cancelled["output_chars"] == len(DELTAS[0]) and cancelled["first_token_ms"] >= 0
    assert not events(caplog, "estimation_generated")


def test_cancelled_openai_stream_logs_no_usage(fake_openai, caplog):
    fake_openai(FakeOpenAIStream(openai_chunks(DELTAS)))
    with caplog.at_level(logging.INFO, logger="app"):
        stream = svc.stream_estimation(TRANSCRIPTION, make_openai_settings())
        next(stream)
        stream.close()
    [cancelled] = events(caplog, "estimation_cancelled")
    assert CANCELLED_KEYS <= cancelled.keys()
    for field in (
        "input_tokens",
        "cache_read_input_tokens",
        "cache_creation_input_tokens",
        "output_tokens",
        "cost_usd_known",
    ):
        assert cancelled[field] is None, field
    assert cancelled["provider_request_id"] == "chatcmpl_stream"


def test_no_key_or_transcription_in_streamed_call_logs(fake_anthropic):
    buffer = io.StringIO()
    configure_logging("production", "DEBUG", stream=buffer)
    fake_anthropic(FakeAnthropicStream(DELTAS))
    list(svc.stream_estimation(TRANSCRIPTION, make_settings()))
    fake_anthropic(FakeAnthropicStream(DELTAS))
    stream = svc.stream_estimation(TRANSCRIPTION, make_settings())
    next(stream)
    stream.close()
    output = buffer.getvalue()
    assert "estimation_generated" in output and "estimation_cancelled" in output
    assert FAKE_ANTHROPIC_KEY not in output
    assert "Zorzal-7781" not in output and TRANSCRIPTION not in output


# --------------------------------------------------------------------------- secrecy


def test_no_key_or_transcription_in_logs(api_client, fake_anthropic, monkeypatch):
    """Everything logged at DEBUG during a success and a failure: no key, no transcription."""
    buffer = io.StringIO()
    configure_logging("production", "DEBUG", stream=buffer)
    fake_anthropic()
    assert api_client.post(URL, json={"transcription": TRANSCRIPTION}).status_code == 200
    fake_anthropic(status_error(anthropic.AuthenticationError, 401))
    assert api_client.post(URL, json={"transcription": TRANSCRIPTION}).status_code == 502
    output = buffer.getvalue()
    assert "estimation_generated" in output and "llm_request_failed" in output
    assert FAKE_ANTHROPIC_KEY not in output
    assert "Zorzal-7781" not in output and TRANSCRIPTION not in output
    assert not re.search(r"sk-ant-[A-Za-z0-9_-]{8,}", output)
