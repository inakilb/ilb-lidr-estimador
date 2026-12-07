# Design

## Context

Today the chat (`streamlit_app.py`) imports `stream_estimation()` and runs it in process. The API offers only `POST /api/v1/estimate`, which returns the whole estimation at once.

The course's `session_3_live` has `POST /api/v1/estimate/stream`, built on `sse-starlette`:

- `token` events with raw text;
- `done` with `[DONE]`;
- `error` with raw text;
- the sync stream driven through `loop.run_in_executor`.

Its Streamlit app parses the SSE by hand from `httpx.stream`.

This change adds the HTTP side only. The chat moves to it in the follow-up change, `chat-uses-api`. These decisions were taken while exploring:

- the chat will be API-only;
- `done` carries the full `EstimationResponse`;
- the chat builds its reports from the `done` JSON;
- input validation stays in the API (422 only).

`stream_estimation()` already provides what an HTTP stream needs:

- its checks run eagerly: model, provider, key, and the cache lookup;
- it returns a sync `EstimationStream` that yields text deltas, then exposes `.result`;
- the fallback walk happens before the first delta;
- `close()` stops the provider stream and logs `estimation_cancelled`;
- a cancelled or failed stream is never cached.

So this change is mostly transport.

## Goals / Non-Goals

**Goals:**

- `POST /api/v1/estimate/stream` with a structured event protocol (`token`, `done`, `error`).
- Errors before the first token as normal HTTP errors, identical to `POST /estimate`.
- The provider stream closed when the client leaves.
- `GET /api/v1/config` and `GET /api/v1/context`, so a frontend needs nothing from `app.*`.
- Everything checkable with `curl` and tested offline.

**Non-Goals:**

- Changing the chat. It keeps calling the service in process until `chat-uses-api`, and keeps its own `model_choices()` until then.
- Changes to `POST /estimate` or `/health`.
- Authentication or rate limiting: that is the planned API key auth change.
- A browser `EventSource` (GET-only) client, or SSE reconnection (`id`, `Last-Event-ID`, `retry`). A dropped estimation is simply sent again.
- A Compose service for the chat.

## Decisions

### 1. `sse-starlette`, not FastAPI's native SSE

This was settled by a spike against FastAPI 0.165 and Starlette 1.10 on uvicorn 0.54. The provider was a sync generator with slow deltas, and the client read three events and disconnected:

| Variant | Provider generator closed? |
|---|---|
| FastAPI `EventSourceResponse` (`fastapi.sse`), sync route | No: stalls at the next delta, never closed (checked after 60 s) |
| Same, async route with deltas from the threadpool | No |
| Same, plus `request.is_disconnected()` before each delta | No |
| Starlette `StreamingResponse` plus a task watching `receive()` for `http.disconnect` | Yes, within one delta |
| `sse-starlette` 3.7.1 `EventSourceResponse` | Yes, within one delta |

With the native response, an abandoned request keeps a generator, and a worker thread, alive forever. The provider keeps generating and charging, and `estimation_cancelled` is never logged.

Why `sse-starlette`:

- the course uses it;
- it handles disconnects, keep-alive pings (15 s by default) and SSE encoding;
- it sends `Cache-Control: no-store` and `X-Accel-Buffering: no`;
- it ends open streams on server shutdown;
- its only dependencies, `starlette` and `anyio`, are already installed.

Alternative: the hand-written `StreamingResponse` (about 20 lines, no dependency). Rejected because it means writing our own encoding and pings, and diverging from the course for no gain. It remains the fallback if `sse-starlette` ever becomes a problem.

### 2. Drive the sync stream one delta at a time in the threadpool, and close it in `finally`

The route is `async`. Each delta is pulled with `await run_in_threadpool(next, stream, _END)`. The sentinel default matters: a `StopIteration` must never cross an await. `EstimationStream.__next__` sets `.result` before it re-raises, so `.result` is available after the sentinel.

The generator's `finally` runs `await run_in_threadpool(stream.close)`. On a finished stream that is a no-op. On a cancelled stream it closes the provider stream and logs `estimation_cancelled`.

When `sse-starlette` cancels the generator because the client left:

- the cancellation is delivered after the `next()` in flight returns, because the threadpool call is not abandoned on cancel;
- so `close()` never runs while the generator is still executing in another thread (that would be "generator already executing");
- a request is cancelled after at most one more delta, as the spike showed.

Alternative: `iterate_in_threadpool`. Rejected because it gives no explicit close of our stream. The course's `run_in_executor`: equivalent, but it bypasses anyio's cancellation.

### 3. Wait for the first delta before opening the response

The route works in this order:

1. It calls `stream_estimation()`. Its eager checks raise model, provider and configuration errors.
2. It awaits the first delta. That covers the whole fallback walk and an `IncompleteEstimationError` with no text.
3. Only then does it return the `EventSourceResponse`.

Any failure up to step 2 goes through the same mapping as `POST /estimate` and becomes an `HTTPException`: same status, `detail` and `Retry-After`. A client can therefore read the HTTP status code and handle it exactly as it does for the non-streaming route. A 503 is a real 503, not a 200 with an error inside.

The first delta is yielded as the first `token` event.

Trade-off: headers arrive only with the first token. For a cache hit that is immediate. For a miss it is the model's time to first token, up to about a minute in the worst case of retries plus fallback. Clients need a read timeout above that. The chat change will use about 150 s.

Alternative: open the stream at once and report everything as events. Rejected because every client would then have to parse a 200 to find a 422.

### 4. Event payloads are JSON

- `token`: `data: {"text": "..."}`. SSE `data` fields end at a newline. Raw text would need multi-line `data:` handling, and the course's hand parser would break on the estimation's Markdown table rows.
- `done`: `EstimationResponse.from_result(stream.result).model_dump_json()`. This is the same builder as `POST /estimate`, so the two bodies cannot drift.
- `error`: a small `StreamError` model `{status_code, detail, retryable, reason}`, with `reason`:
  - the `LLMUpstreamError.reason` values (`rate_limited`, `server_error`, `timeout`, `connection`, `quota_exhausted`, `auth_error`, `rejected`);
  - `incomplete` for `IncompleteEstimationError`;
  - `internal` for anything else.

The event names keep the course's: `token`, `done`, `error`.

### 5. One error mapping for both routes

`_to_http_exception()` is split:

- a pure `_error_status(error) -> (status_code, headers)`;
- one logging helper that writes `estimation_failed` with `streamed`.

`POST /estimate` and the stream's pre-stream path still raise `HTTPException`. An `error` event reuses the same status code. `retryable` is the error's own value: `LLMUpstreamError.retryable`, false otherwise.

An unexpected exception after the first token cannot reach the request ID middleware's generic 500, because the headers are already sent. The route therefore:

- logs it once as `estimation_failed` at ERROR level, with its traceback (`log.exception`) and `streamed` true;
- sends the generic `error` event, without the message.

### 6. Where things live

- **`app/routers/estimations.py`:** the stream route, next to `POST /estimate`, sharing the settings dependency and the error mapping.
- **New `app/routers/config.py`:** `GET /config` and `GET /context`, tagged `config`, mounted by `app/main.py` with the `/api/v1` prefix.
- **Schemas:**
  - `app/schemas/estimation.py` gets `TokenEvent` and `StreamError`;
  - a new `app/schemas/config.py` gets `ConfigResponse`, `ProviderOptions`, `FallbackTarget` and `ContextResponse`, plus `SystemPrompts` and `ExampleEntry`.

  `/health` has its own `FallbackTarget` in `main.py`. The config schema reuses the same shape, and `main.py` imports it so there is one definition.
- **`llm_service.provider_models(settings, provider)`:** the default model first, then the provider's other catalog models sorted. This is the logic of the chat's `model_choices()`, moved to the service so the API owns it. The chat switches to `/config` in the next change and drops its copy then.
- **Config data:**
  - `available_providers()` (providers with a key, configured first);
  - `default_model()`;
  - `fallback_order()`;
  - `cache_enabled = bool(settings.redis_url)`. Redis is not pinged; `/health` already reports reachability.
- **Context data:** `build_system_prompt(True|False)` and `ESTIMATION_EXAMPLES`, exactly what the LLM receives.

### 7. Logging and the request ID

The request ID middleware passes `receive` through, so `sse-starlette`'s disconnect listener sees `http.disconnect`.

structlog's contextvars reach the stream: anyio copies the context into tasks, and `to_thread` copies it into threads. So `estimation_generated`, `estimation_cancelled` and the cache and fallback events carry the `request_id`.

`request_completed` is logged when the whole response ends, with the start status (200). Its `duration_ms` is the stream's total time.

### 8. Tests

- **Stream route:**
  - Starlette `TestClient`, using `client.stream("POST", ...)`, with `_completion` faked as today (`helpers` builds the stream chunks).
  - A small `helpers.sse_events(response)` parser returns `(event, data)` pairs.
  - The cases cover the spec scenarios: tokens and `done`, 422 parity, pre-stream 503 with `Retry-After`, fallback, error events, a cache hit (fakeredis), logging, OpenAPI.
- **Disconnect:**
  - `TestClient` does not send `http.disconnect` when a client stops reading. So one test runs the real app on uvicorn in a background thread (free port, `uvicorn.Server`), reads three events with `httpx` and closes.
  - It then waits, bounded, for the fake provider stream to be closed and checks `estimation_cancelled` and no `cache_stored`.
  - The fake `_completion` yields slow chunks.
- **Config endpoints:** `TestClient` with settings overrides for one provider, two with fallback, an off-catalog `LLM_MODEL`, cache on and off, and an invalid configuration (500). There is also a check that no key, key variable name or Redis credential appears in the body.

## Risks / Trade-offs

- **[New supply-chain dependency]** → `sse-starlette` is small, depends only on packages we already have, and is used by the course. It is locked in `uv.lock` and exported with hashes. Upgrades are deliberate, like any locked package.
- **[Headers wait for the first token]** → This is intentional (Decision 3). Clients need a read timeout above the worst-case time to first token. It is documented in the README and the OpenAPI description.
- **[One threadpool thread per active stream]** → Starlette's default limit is 40 threads, far above this project's load. A cancelled stream frees its thread within one delta (Decision 2).
- **[Keep-alive comments in the stream]** → Hand-written parsers must skip lines starting with `:`. `helpers.sse_events()` does, and the chat's parser will too.
- **[`sse-starlette` internals change]** → The disconnect test runs against a real server, so a regression in cancellation fails CI rather than going unnoticed.
- **[The stream route's `request_completed` reports 200 for a stream that ended in `error`]** → The `estimation_failed` event, with `streamed` true, records the real outcome.

## Migration Plan

This is additive. Existing routes, the chat and `/health` do not change. Rollback means removing the routes and the dependency. The follow-up change `chat-uses-api` depends on this one.

## Open Questions

None. The protocol, error handling and placement were settled while exploring.
