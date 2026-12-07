# Design

## Context

`streamlit_app.py` imports `stream_estimation()`, `get_settings()`, the model catalog, `available_providers()`, `fallback_order()`, `build_system_prompt()` and `ESTIMATION_EXAMPLES`, and runs the estimation in process.

`add-estimate-stream-endpoint` gave the API everything a frontend needs:

- `POST /api/v1/estimate/stream`: `token`, `done` (the full `EstimationResponse`) and `error` events, real HTTP errors before the first token, and the provider stream closed on disconnect;
- `GET /api/v1/config`: providers with a key, models with the default first, fallback order, `cache_enabled`;
- `GET /api/v1/context`: both system prompts and the examples.

These decisions were taken while exploring:

- the chat is API-only, with no in-process mode;
- reports are built from the `done` JSON;
- validation is the API's 422 only (no local `EstimationRequest` check);
- `X-Request-ID` per estimation;
- an injectable client for tests;
- the chat stays on the host (no Compose service).

The current metrics summary (`reply["metrics"]`) is what the sidebar and both HTML reports read. Keeping its keys unchanged keeps `app/report.py` and its tests untouched.

## Goals / Non-Goals

**Goals:**

- The chat talks to the service only over HTTP, through one small client module.
- The same behaviour on screen as today: streaming, interruption note, metrics, options, cache and fallback captions, reports, Spanish messages.
- No API key in the chat process.
- The test suites stay offline and end to end (chat → HTTP → real app → faked `_completion`).

**Non-Goals:**

- A Compose service or Docker image for the chat.
- Auth between the chat and the API: that comes with the planned API key auth change.
- Retrying failed requests from the chat. The API already retries and falls back.
- Changing the report format or the sidebar layout.

## Decisions

### 1. The client lives in `api_client.py` at the repository root

The module holds:

- `ChatSettings`;
- `EstimatorClient`;
- `ApiError` and `ApiUnavailable`;
- a small SSE line parser;
- `make_http_client(settings)`.

**Why not inside `streamlit_app.py`.** `AppTest` executes the script file fresh on every run, so nothing defined in it can be patched from a test. A separate, imported module stays in `sys.modules`, and tests patch `api_client.make_http_client` to return `TestClient(app)`. It is also testable on its own, with `httpx.MockTransport` and with `TestClient`.

**Why not in `app/`.** `app/` is the API package, shipped in the Docker image. The client is frontend code, like `streamlit_app.py`, and lives next to it (an extra file, like `scripts/`).

### 2. `ChatSettings` reads three variables and ignores the rest

`ChatSettings` is pydantic-settings with `env_file=".env"` and `extra="ignore"`. Its fields are `estimator_api_base_url` (http/https URL, default `http://localhost:8000`, trailing slash removed), `app_env` and `log_level`.

The chat can share the API's `.env` without ever holding a key: pydantic drops undeclared variables. The API's `Settings` already ignores extra variables, so `ESTIMATOR_API_BASE_URL` in `.env` does not affect it.

An invalid URL raises `ValidationError`. The chat shows it as a warning naming the variable, and the page still renders.

### 3. `stream_estimation()` is a generator over `httpx.Client.stream`

```text
client.stream_estimation(text, options)
  └─ with http.stream("POST", "/api/v1/estimate/stream", json=..., headers={X-Request-ID}) as r:
       status != 200 → read body → ApiError(status, detail, retryable=status == 503)
       for (event, data) in sse_events(r.iter_lines()):
           token → yield data["text"]
           done  → self.result = data; return
           error → raise ApiError(data["status_code"], data["detail"], data["retryable"], data["reason"])
  httpx.ConnectError / TimeoutException → ApiUnavailable(base_url)
```

The chat wraps it in `st.write_stream`.

**Interruption.** When Streamlit raises `StopException` inside `write_stream`, the generator is closed. The `with` block then closes the HTTP response, and the API (sse-starlette) sees the disconnect and closes the provider stream, which logs `estimation_cancelled`. The chat keeps its `finally` that records the interruption note.

**The SSE parser.** About 20 lines: `event:` and `data:` fields, blank line ends an event, `:` comments skipped, multi-line `data` joined. That avoids adding `httpx-sse` for one format we control. It is the same logic as `tests/helpers.sse_events()`, which may then reuse it.

**Timeouts.** `httpx.Timeout(connect=5, read=150)` for the stream: the API sends nothing before the first token, which can take retries plus fallback. Reads on the GET routes time out after 10 s.

### 4. Metrics are built from `done`, with timings added to `EstimationResponse`

`metrics_from_response(done, created_at)` replaces `estimation_metrics(result, created_at)` and produces the same keys:

- **`usage.*`:** the four token counts;
- **`validation`:** `evaluate` (not null), `score`, and `failed_checks` (the `checks` entries that are `false`, in order: what `EstimationEvaluation.failed` gives);
- **`cache`:** `cache_status`, `cached_at`, `saved_cost_usd`;
- **`fallback`:** the four `fallback_*` keys.

The summary also needs `llm_duration_ms` and `first_token_ms`, which `EstimationResponse` does not carry today. Two options were considered:

- **Measure them in the chat (wall clock from send to `done`).** Rejected: the numbers would include HTTP overhead, and a cache hit would show a tiny "response time" instead of "—". That pollutes comparisons between models in the comparison report.
- **Add them to `EstimationResponse` (chosen).** The service measures them already (`EstimationResult.llm_duration_ms`, `first_token_ms`), so the response just exposes them: `llm_duration_ms` is null on a cache hit, and `first_token_ms` is null for the non-streaming route. This is additive for `POST /api/v1/estimate` and the `done` event, and useful to any client.

The `cached_at` ISO string from the API (UTC, `Z` suffix) is parsed by `report.cached_at_local()` unchanged, since Python 3.11's `fromisoformat` accepts `Z`.

### 5. Sidebar data per run, from `/config` and `/context`

Each script run calls `client.config()` and `client.context()`. Streamlit reruns on every interaction, but both are local GETs of a few milliseconds, and fetching every time means a restarted or reconfigured API shows at once, with no stale cache to invalidate.

`/config` doubles as the reachability check, replacing the separate `/health` call considered while exploring:

- a connection error → "API no disponible en <URL>" with the uvicorn command;
- a 500 → its `detail`, which names the variables at fault without values.

What happens to each sidebar element:

- **Options:** they come from `/config`: provider list, models of the selected provider, fallback order, `cache_enabled`, and the configured provider and model.
- **The "Sin API key: …" caption:** it named key variables, which `/config` deliberately never returns. It becomes a neutral caption: only providers with a key configured on the API are listed.
- **`model_choices()`:** removed; `/config` already orders the models.

### 6. Validation by the API

`validate_transcription()` is removed and every message is sent. A 422 whose `detail` is a list with an entry for `["body", "transcription"]` becomes the same Spanish warning as today:

- `string_too_long` → the maximum with the message's length;
- anything else → the minimum with the trimmed length.

The text length is counted locally only to word the message; the limits come from `app.schemas.limits`, a dependency-free module (re-exported by `app.schemas.estimation`): importing `app.schemas.estimation` itself would load the LLM service and LiteLLM into the chat process. A test imports the chat's modules in a fresh interpreter and checks that neither `app.services` nor LiteLLM is loaded. Other 422s (model or provider) carry a string `detail` and are shown as errors ("configuración no soportada").

The reply kind stays `invalid` (an `st.warning`), so the metrics section treats it as before. No LLM call is made, because the API rejects the request first.

### 7. Error mapping

`_error_message(error)` maps an `ApiError` or `ApiUnavailable` to the Spanish intro plus `Detalle: <detail>`:

| Failure | Spanish intro |
| --- | --- |
| retryable (503, or an `error` event with `retryable`) | "El proveedor del LLM no está disponible ahora mismo. Vuelve a intentarlo." |
| 502 or a non-retryable upstream `error` event | "Error del proveedor del LLM." |
| `reason` `incomplete` | "El modelo no devolvió una estimación completa." |
| non-validation 422, or 501 | "Configuración no soportada." |
| HTTP 500 (the API's configuration is invalid) | "La API no está bien configurada (revisa su `.env`): <detail>", the variables named, no values |
| `reason` `internal` (an `error` event) | "No se pudo generar la estimación." |
| `ApiUnavailable` | "La API no está disponible en <URL>. Arráncala con `uv run uvicorn app.main:app`." |

The partial-text note is unchanged.

Logging: `ui_estimation_failed` with `status_code`, `reason`, `partial` and `request_id`. The chat binds the request ID it sends, so its log line matches the API's events for the same request.

### 8. Tests

- **Chat suites (`tests/test_streamlit_app.py`).** A fixture patches `api_client.make_http_client` to return `TestClient(app)` for the real app. The API reads its settings from the environment, as the tests already arrange (`configured` sets the fake key), and the `fake_anthropic`/`fake_openai` fixtures fake `_completion`. So the existing assertions on LLM calls (system prompt, user message, model) still hold, end to end.
- **Interruption.** `TestClient` buffers the whole ASGI response before returning it, so it cannot show the server-side cancellation. The interruption test therefore checks that the chat closed the HTTP response, through a wrapper recording the responses. The server side is covered by the stream endpoint's live disconnect test.
- **API down.** A test makes the factory return an `httpx.Client` whose `MockTransport` raises `ConnectError`, and checks the warnings and the error reply.
- **The client itself (`tests/test_api_client.py`).** It covers:
  - parsing, including comments and newlines;
  - HTTP errors, including the 422 list detail;
  - `error` events;
  - `ApiUnavailable` on connection error and timeout;
  - `X-Request-ID` sent;
  - closing mid-stream closing the response;
  - `ChatSettings` defaults, URL validation and ignored keys.

## Risks / Trade-offs

- **[Two processes to run locally]** → The README shows both commands, and the chat's warning gives the uvicorn command when the API is down. Compose still starts the API (and Redis), so the chat on the host works against it with the default URL.
- **[A slow or stalled API blocks the chat run]** → The read timeout is 150 s on the stream, and the user can always send a new message, which interrupts the run and closes the request.
- **[Per-run GETs]** → These are two small local requests per interaction. If the API is remote and slow, caching with a short TTL can be added later; not needed now.
- **[TestClient does not stream]** → The chat suites test what the chat does; the true streaming and cancellation behaviour is tested against real uvicorn in the stream endpoint tests.
- **[Level-1 brief asks for local validation]** → This was a deliberate decision. The limits and messages are unchanged on screen, and the API stays the single source of the rule.
- **[Response schema grows two fields]** → They are additive and documented. Existing clients ignore unknown fields.

## Migration Plan

1. Deploy the API change (timings); it is backwards compatible.
2. Switch the chat.

Locally: start uvicorn before Streamlit. Rollback means reverting the chat file and the client module. The API keeps working for any client.

## Open Questions

None.
