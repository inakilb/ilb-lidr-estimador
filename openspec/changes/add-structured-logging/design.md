# Design

## Context

- **Today:** `app/main.py`'s `lifespan` calls `logging.basicConfig` with a text format and sets the `app` logger level from `LOG_LEVEL` (INFO fallback when the configuration is invalid). Modules use `logging.getLogger(__name__)` with %-style messages, at 14 call sites in `main.py`, `routers/estimations.py` and `services/llm_service.py`.
- **uvicorn** installs its own handlers for `uvicorn`, `uvicorn.error` and `uvicorn.access`, with `propagate=False`.
- **The SDKs** log through the standard library.
- **Tests read log text in two places:** `test_app.py` (an ERROR record mentioning `ANTHROPIC_API_KEY`) and `test_llm_service.py` (`score=0.818` in a message), both through pytest's `caplog`, which captures standard-library records.
- **The course's `session_2`** uses `structlog.configure(..., logger_factory=PrintLoggerFactory())` with a JSON or console renderer by `APP_ENV`. Standard-library loggers are left out, so uvicorn and SDK logs keep the plain format.
- `APP_ENV` is a free string; `development` is the default.

## Goals / Non-Goals

**Goals:**

- One structured format for every log line, JSON in production, consumable by an observability stack without parsing rules.
- A request ID connecting all the lines of one request, visible to the client.
- No secrets or transcriptions in logs, now enforced by a test.
- Keep pytest's `caplog` working.

**Non-Goals:**

- Shipping logs anywhere (agent, OpenTelemetry exporter, cloud sink): stdout is the interface, as is usual for containers.
- Tracing or `trace_id` correlation: a future observability step, which this design leaves room for (a contextvar field).
- Logging request or response bodies. Only metadata, counts and costs are logged.

## Decisions

- **structlog on top of the standard library, not instead of it.**
  - `structlog.configure(logger_factory=structlog.stdlib.LoggerFactory(), wrapper_class=structlog.stdlib.BoundLogger, processors=[..., ProcessorFormatter.wrap_for_formatter])`.
  - One root handler uses `structlog.stdlib.ProcessorFormatter`, with the same shared processors as `foreign_pre_chain` and the renderer.
  - Result: structlog events and plain `logging` records (uvicorn, SDKs) go through **the same processors and renderer**.
  - Alternative: `PrintLoggerFactory`, as in the course. Simpler, but it bypasses the standard library, so third-party lines stay unstructured and `caplog` sees nothing.
- **Shared processors:**
  - `merge_contextvars`, which adds the request ID;
  - `add_logger_name`, `add_log_level`;
  - `TimeStamper(fmt="iso", utc=True)`;
  - `StackInfoRenderer`, `format_exc_info`;
  - `PositionalArgumentsFormatter`, for third-party %-style messages.

  The renderer is `JSONRenderer()` when `APP_ENV == "production"`, otherwise `ConsoleRenderer(colors=<stdout is a TTY>)`, so files and CI logs don't get colour codes.
- **`app/logging_config.py: configure_logging(app_env, log_level)`**, which is idempotent:
  - it replaces the root handlers, so `--reload` and tests don't stack handlers;
  - it sets the root logger to WARNING and `app` to `log_level`;
  - it clears the handlers on `uvicorn` and `uvicorn.error` and lets them propagate to root;
  - it disables `uvicorn.access`, since `request_completed` replaces it.

  `lifespan` calls it with the settings, or with `("development", "INFO")` when the configuration is invalid, and then logs `invalid_configuration`.
- **Loggers in our modules:** `structlog.stdlib.get_logger(__name__)`, so the names stay `app.services.llm_service` and so on, which keeps the `app` level hierarchy and the `logger` field meaningful.
  - The call sites become `log.info("estimation_generated", ...)` and similar, with snake_case event names.
  - `logging.getLogger("app")` in `main.py` stays only to set the level.
- **Request ID middleware** (`app/middleware.py`), a small pure ASGI middleware rather than `BaseHTTPMiddleware`, which buffers responses:
  1. read `X-Request-ID`, accepting `^[A-Za-z0-9._-]{1,64}$`, otherwise `uuid4().hex`;
  2. `structlog.contextvars.clear_contextvars()`, then `bind_contextvars(request_id=...)`;
  3. add the header to the response start message;
  4. log `request_completed` with `method`, `path` (without the query string), `status_code` and `duration_ms` (monotonic clock, 1 decimal).

  It is added in `main.py` with `app.add_middleware`. The pattern rejects header injection and log forging (newlines) by construction.
- **Secrecy test:**
  - capture all output with the JSON renderer while a fake-client estimation runs, using a distinctive fake key and transcription;
  - assert that neither appears.

  The service already logs only lengths; the test keeps it that way.
- **Tests and `caplog`:** with `ProcessorFormatter`, structlog events reach `caplog` as standard records whose `msg` is the event dict.
  - The two existing assertions change from searching `getMessage()` to inspecting the dict, for example `record.msg["event"] == "estimation_evaluated"` and `record.msg["score"] == 0.818`.
  - The new tests call `configure_logging` and render to a captured stream, checking the JSON and console output.
- **Dependency:** `uv add structlog` (a current release, pinned by `uv.lock`), then the documented `uv export` to regenerate `requirements.txt`, which CI checks.

- **Logging gaps closed in the same change** (found by reviewing every log call):
  - **Unexpected errors:** today an unmapped exception reaches uvicorn as a bare "Exception in ASGI application". A FastAPI `exception_handler(Exception)` logs `unhandled_exception` with `log.exception(...)`, which records the traceback and the request ID from the context, and returns `500 {"detail": "Internal server error"}` without the exception text. The handler runs inside the request ID middleware, so the response still gets `X-Request-ID` and `request_completed` sees the 500. The middleware also wraps the inner call in `try/finally`, so `request_completed` is logged even if something escapes.
  - **Cost on incomplete answers:** `_build_result` currently raises on truncation or refusal before computing the cost. The check moves after the token and cost calculation, logs `estimation_incomplete`, then raises the same `IncompleteEstimationError`. The API response is unchanged.
  - **LLM call duration and provider metadata:** each provider function measures the call with `time.perf_counter()` and passes `llm_duration_ms`, `provider_request_id` (`response._request_id` for Anthropic, `response.id` for OpenAI), `model_snapshot` (`response.model`) and `stop_reason` into the result logging. They move from DEBUG to INFO. `transcription_chars` replaces the DEBUG "Requesting estimation" line, and the request is logged at DEBUG as `llm_request_started`.
  - **One event per provider failure:** the service logs `llm_request_failed` with the classified error. The router's `estimation_failed` keeps only `status_code` and `error_type`, so the message isn't repeated.
  - **SDK retries:** both SDKs log retries only at INFO in `anthropic._base_client` and `openai._base_client`. Their other messages there are DEBUG (checked in anthropic 2.12 and openai 3.57), so those two loggers are set to INFO while the `anthropic`, `openai` and `httpx2` parents stay at WARNING.
  - **Shutdown:** `lifespan` logs `app_stopped` after `yield`.

## Risks / Trade-offs

- [Reconfiguring uvicorn's loggers inside `lifespan` happens after uvicorn printed its first startup lines] → Those few lines keep uvicorn's default format. Everything from application startup on is structured. Acceptable, and the README notes it.
- [Disabling `uvicorn.access`] → `request_completed` carries more (request ID, duration). The Docker health check hits `/health` every 30 seconds, so those requests appear as `request_completed` events at INFO level. Documented; a filter can come later if they are noisy.
- [Console colours in non-TTY output] → Disabled automatically when stdout is not a TTY.
- [`provider_request_id` for Anthropic comes from `response._request_id`, a private attribute] → It's the documented way to get the request ID in the Python SDK. If it's missing, the field is logged as `null` rather than failing.
- [A generic 500 body hides the error from the client] → Intentional: exception text can contain internal details. The `X-Request-ID` header lets the client quote the request, and the log has the full traceback.
- [Tests depending on global logging state] → `configure_logging` is idempotent and resets handlers. The autouse isolation fixture resets structlog's context variables.
