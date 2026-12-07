# Tasks

## 1. Dependency

- [x] 1.1 Add `sse-starlette` as a runtime dependency (`uv add sse-starlette`), check that it brings no new transitive packages beyond `starlette`/`anyio`, and re-export `requirements.txt` with hashes (`uv export --no-emit-project --no-dev --format requirements-txt -o requirements.txt`)
- [x] 1.2 Update the dependency tests (`tests/test_structure.py` or wherever `requirements.txt`/`pyproject.toml` contents are checked) so `sse-starlette` is declared and pinned with hashes

## 2. Shared pieces

- [x] 2.1 Add `provider_models(settings, provider)` to `app/services/llm_service.py` (default model first, then the provider's other catalog models sorted), with unit tests in `tests/test_llm_service.py`
- [x] 2.2 Split the router's `_to_http_exception()` into `_error_status(error)` (status code and headers) and a logging helper that writes `estimation_failed` with `streamed`; keep `POST /estimate` behaviour identical (existing tests in `tests/test_estimations.py` pass unchanged, plus `streamed: false` in the event)
- [x] 2.3 Add `TokenEvent` and `StreamError` to `app/schemas/estimation.py`

## 3. Stream endpoint

- [x] 3.1 Add `POST /estimate/stream` to `app/routers/estimations.py`: async route, `stream_estimation()` with the request options, first delta awaited via `run_in_threadpool(next, stream, _END)` before the response, pre-stream failures raised as `HTTPException` through `_error_status()`
- [x] 3.2 Return `sse_starlette.EventSourceResponse` over an async generator: the first delta, then the rest one at a time from the threadpool as `token` events, then `done` (`EstimationResponse.from_result(stream.result)`); `error` events for `LLMServiceError` and for unexpected exceptions (logged as `estimation_failed` at ERROR with the traceback, generic detail); `stream.close()` in `finally` via the threadpool
- [x] 3.3 Document the route in OpenAPI: summary, description (event types, headers wait for the first token), `text/event-stream` 200 response, the same error responses as `POST /estimate`
- [x] 3.4 Add `helpers.sse_events(response)` to `tests/helpers.py` (parses `event:`/`data:` lines, skips `:` comments, decodes JSON data)
- [x] 3.5 Create `tests/test_estimate_stream.py` with `TestClient` streaming tests: tokens then `done` (validates as `EstimationResponse`, estimation equals the joined tokens), newlines in tokens, 422 parity with `POST /estimate`, options passed through, cache hit streamed (fakeredis), 422 for unsupported model and unconfigured provider, pre-stream 503 with `Retry-After`, pre-stream 502 for an incomplete estimation with no text, fallback before the first token, `error` event for a retryable failure partway, `incomplete` error event, generic 500 error event for an unexpected exception, nothing after the terminal event, `estimation_failed` logging with `streamed`, request ID on the stream's events, route in OpenAPI
- [x] 3.6 Add the disconnect test: the real app on uvicorn in a background thread (free port), a fake provider stream with slow deltas, an `httpx` client that reads three `token` events and closes; assert within a bounded wait that the provider stream was closed, `estimation_cancelled` was logged once and `cache_stored` was not

## 4. Config endpoints

- [x] 4.1 Create `app/schemas/config.py`: `FallbackTarget`, `ProviderOptions`, `ConfigResponse`, `SystemPrompts`, `ExampleEntry`, `ContextResponse`; make `app/main.py` import `FallbackTarget` from it instead of defining its own
- [x] 4.2 Create `app/routers/config.py` (tag `config`): `GET /config` from `available_providers()`, `default_model()`, `provider_models()`, `fallback_order()` and `bool(settings.redis_url)`; `GET /context` from `build_system_prompt(True/False)` and `ESTIMATION_EXAMPLES`; settings from the estimations router's `settings_dependency`
- [x] 4.3 Include the config router in `app/main.py` with the `/api/v1` prefix
- [x] 4.4 Create `tests/test_config_endpoints.py`: one provider, both with fallback (each provider's order), off-catalog `LLM_MODEL` first, cache on/off without the URL, invalid configuration 500, no key/key variable name/Redis credential in the body, no LLM or Redis call, prompts equal `build_system_prompt()`, examples equal `ESTIMATION_EXAMPLES`, both routes in OpenAPI under `config`
- [x] 4.5 Add the fastapi-app scenarios (config routes and stream route reachable, not 404) to `tests/test_app.py`; update `tests/test_structure.py` if it lists the package files

## 5. CI and docs

- [x] 5.1 Extend the CI smoke step in `.github/workflows/ci.yml`: `POST /api/v1/estimate/stream` with `transcripciones/vacia.json` returns 422, `GET /api/v1/config` returns 200 with the job's provider, `GET /api/v1/context` returns 200; adjust `tests/test_ci_workflow.py` if it checks the smoke steps
- [x] 5.2 README (Spanish): the three new endpoints, a `curl -N` example of the stream with sample output (`token`, `done`, `error`), the error rules (HTTP before the first token, `error` event after), `curl` examples for `/config` and `/context`, and a note that the chat still calls the service in process until the next change
- [x] 5.3 CLAUDE.md: the new routes, `app/routers/config.py`, `app/schemas/config.py`, `sse-starlette` and why (the spike result), in the target architecture and the request flow

## 6. Verification

- [x] 6.1 `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .` pass
- [x] 6.2 Live check by the user: `curl -N` stream against the running API (tokens then `done`, cost and cache in `done`), a second identical request is a cache hit, `Ctrl+C` mid-stream logs `estimation_cancelled`, `/api/v1/config` and `/api/v1/context` show the expected providers and prompts, Swagger lists the three routes
