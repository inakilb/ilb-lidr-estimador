# Proposal

## Why

The course moves to structlog in its own branches (`session_2` configures it in `main.py`), and the next sessions build on it. Today our logs are plain text from the standard library (`2026-11-29 18:58:22,997 INFO app.services.llm_service: Estimation evaluation: is_estimation=True, score=1.0, …`). That is readable in a terminal but hard to search or aggregate. Structured logs, one event with named fields per line and JSON in production, are what an observability stack (Loki, ELK, Datadog, CloudWatch, and OpenTelemetry later) consumes directly. With a request ID, all the lines of one request can be followed together.

## What Changes

- **Add `structlog`** as a runtime dependency. `requirements.txt` is regenerated and the Docker image includes it.
- **A logging setup module, `app/logging_config.py`,** called once at startup, in the existing `lifespan`:
  - `APP_ENV=production` renders **JSON**, one object per line; any other environment renders structlog's readable, coloured **console** output;
  - every event carries a timestamp (ISO 8601, UTC), the level, the logger name, the event name, the request ID when there is one, and its own fields;
  - **all loggers share that format**: our code, uvicorn (server and access logs) and the Anthropic and OpenAI SDKs. The standard-library loggers are routed through structlog's formatter, not left in their old format, which is a gap in the course version;
  - `LOG_LEVEL` sets the level of our `app` loggers, as today; third-party loggers stay at WARNING, so the SDKs' debug output stays out even with `LOG_LEVEL=DEBUG`.
- **Logging gaps closed** (found by reviewing every log call):
  - unexpected errors are logged as `unhandled_exception`, with traceback and request ID, and the client gets a generic 500 that still carries `X-Request-ID`;
  - truncated or refused answers log their tokens and cost (`estimation_incomplete`): they are billed even though the client gets a 502;
  - each estimation logs the LLM call's own duration, the provider's request ID (what provider support asks for), the model snapshot and the stop reason at INFO;
  - a provider failure is logged once (`llm_request_failed`), not twice;
  - the SDKs' automatic retries stay visible at INFO;
  - shutdown is logged (`app_stopped`).
- **Our log calls become events with fields.** For example `log.info("estimation_generated", provider=…, model=…, use_examples=…, tokens=…, cost_usd=…)` and `log.info("estimation_evaluated", score=…, failed=[…])`. The secrecy rule doesn't change: no API keys and no transcription text, only lengths and counts.
- **A request ID middleware.** Each request gets an ID: the incoming `X-Request-ID` header if it is a safe value, otherwise a new UUID. It is bound to every log line of that request and returned in the `X-Request-ID` response header. One `request_completed` event per request records the method, path, status and duration. uvicorn's own access log is turned off to avoid duplicates.
- **Tests** for the JSON and console output, the routing of third-party logs, the request ID (generated, propagated, rejected when unsafe) and secrets never appearing. The two tests that read log text are updated to read event fields.
- **Docs:** the README explains the log format per environment and the request ID, and CLAUDE.md is updated.

## Capabilities

### New Capabilities

- `structured-logging`: the structlog configuration (renderers per environment, shared format for all loggers, levels), the request ID and request events, and the secrecy of logs.

### Modified Capabilities

- `fastapi-app`: "Logging from configuration" is now structlog-based (JSON or console by `APP_ENV`), and the app adds the request ID middleware.

## Impact

- New: `app/logging_config.py`, `app/middleware.py` (request ID), `tests/test_logging.py`.
- Changed: `pyproject.toml`, `uv.lock` and `requirements.txt` (structlog); `app/main.py`; `app/services/llm_service.py` and `app/routers/estimations.py` (log calls); `tests/test_app.py` and `tests/test_llm_service.py` (log assertions); README.md, CLAUDE.md.
- API: one new response header (`X-Request-ID`). No body changes.
- No change to behavior or LLM calls.
