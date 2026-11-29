# Tasks

## 1. Dependency

- [ ] 1.1 `uv add structlog`; regenerate `requirements.txt` with the documented `uv export` command; confirm `uv sync --locked` passes

## 2. Logging setup

- [ ] 2.1 Create `app/logging_config.py`: shared processors, renderer by `APP_ENV` (JSON or console, colours only on a TTY), `ProcessorFormatter` on a single root handler, levels (root WARNING, `app` at `LOG_LEVEL`), uvicorn loggers routed to root, `uvicorn.access` disabled; idempotent
- [ ] 2.2 Create `app/middleware.py`: request ID ASGI middleware (header validation, UUID fallback, contextvars binding, response header, `request_completed` event with duration)
- [ ] 2.3 `app/main.py`: `lifespan` calls `configure_logging` (INFO console fallback on invalid configuration, `invalid_configuration` event), logs `app_started` and `app_stopped`, and adds the middleware; SDK `_base_client` loggers at INFO
- [ ] 2.4 Unexpected errors: `exception_handler(Exception)` logging `unhandled_exception` with traceback and returning a generic 500; the middleware logs `request_completed` in a `finally`

## 3. Log calls

- [ ] 3.1 `app/services/llm_service.py`: structlog logger; `llm_request_started` (debug), `estimation_generated` with `model_snapshot`, `provider_request_id`, `stop_reason`, `transcription_chars` and `llm_duration_ms`, and `estimation_evaluated`, with fields instead of formatted text
- [ ] 3.2 Cost on incomplete answers: compute tokens and cost before the truncation and refusal checks, log `estimation_incomplete`, then raise as today; `llm_request_failed` with `error_type`, `upstream_status` and `retry_after`
- [ ] 3.3 `app/routers/estimations.py`: `invalid_configuration` and `estimation_failed` (`status_code`, `error_type` only) events

## 4. Tests

- [ ] 4.1 `tests/test_logging.py`: JSON lines in production (keys present, parse as JSON), console in development (not JSON), a third-party logger rendered in the same format, levels (`app` at `LOG_LEVEL`, SDK loggers at WARNING), idempotent configuration
- [ ] 4.2 Request ID tests: generated UUID header plus the same `request_id` in events; propagated safe header; unsafe header replaced; `request_completed` fields; header present on error responses
- [ ] 4.3 Secrecy test: no fake key or transcription text in captured logs during an estimation
- [ ] 4.4 Event tests: every `estimation_generated` field present; `estimation_incomplete` with cost on truncation and on refusal (both providers); one `llm_request_failed` plus one `estimation_failed` for a 429 with `Retry-After`; `unhandled_exception` with traceback, generic 500 body, `X-Request-ID` and `request_completed` 500; SDK retry message visible at INFO; `app_started` and `app_stopped`
- [ ] 4.5 Update `tests/test_app.py` and `tests/test_llm_service.py` log assertions to event fields; reset structlog contextvars in the isolation fixture
- [ ] 4.6 Run `uv run pytest`, `ruff check` and `ruff format --check`: all pass

## 5. Verification

- [ ] 5.1 Run the server with `APP_ENV=production` and send `curso-landing.json` (live): every line after startup is JSON, the events share the `request_id` returned in the header, and there are no secrets; record a sample
- [ ] 5.2 Run with `APP_ENV=development`: console output readable; `docker build` still succeeds and the container is healthy (dummy key)

## 6. Documentation

- [ ] 6.1 README (Spanish): a "Logs" section (format per `APP_ENV`, fields, events, `X-Request-ID`, a JSON sample, what is never logged)
- [ ] 6.2 CLAUDE.md: structlog conventions (`structlog.stdlib.get_logger(__name__)`, snake_case events with fields, no secrets or transcriptions), and the new modules in the architecture block
