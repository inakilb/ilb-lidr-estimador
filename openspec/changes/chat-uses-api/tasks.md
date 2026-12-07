# Tasks

## 1. API timings

- [x] 1.1 Add `llm_duration_ms` and `first_token_ms` (number or null, with descriptions) to `EstimationResponse` in `app/schemas/estimation.py`, filled from `EstimationResult` in `from_result()`
- [x] 1.2 Tests: `POST /api/v1/estimate` returns `llm_duration_ms` as a number and `first_token_ms` null, and `llm_duration_ms` null on a cache hit (`tests/test_estimations.py`); the stream's `done` has both as numbers (`tests/test_estimate_stream.py`)

## 2. Dependency

- [x] 2.1 Declare `httpx` in the `ui` group (`uv add --group ui httpx`), re-export `requirements.txt` with hashes, and extend `tests/test_structure.py` to require it in `ui`

## 3. API client module

- [x] 3.1 Create `api_client.py`: `ChatSettings` (`estimator_api_base_url` http/https with default `http://localhost:8000`, trailing slash removed, `app_env`, `log_level`; `.env`, `extra="ignore"`), `make_http_client(settings)`, `ApiError` (status_code, detail, retryable, reason), `ApiUnavailable` (base URL)
- [x] 3.2 Add the SSE line parser (`sse_events(lines)`: `event`/`data`, blank line ends an event, `:` comments skipped, multi-line data joined, JSON decoded) and make `tests/helpers.sse_events()` reuse it
- [x] 3.3 Add `EstimatorClient(http)`: `config()` and `context()` (10 s read timeout), `stream_estimation(transcription, options)` generator over `http.stream` with a new `X-Request-ID` per call (exposed as `request_id`), non-200 → `ApiError` (422 list detail kept, `retryable` for 503), `token` → text, `done` → `result`, `error` → `ApiError`, connection errors and timeouts → `ApiUnavailable`, response closed when the generator is closed; stream timeouts connect 5 s, read 150 s
- [x] 3.4 Create `tests/test_api_client.py`: settings defaults, URL validation, keys in `.env` ignored; parsing (comments, newlines, multi-line data); tokens then result; HTTP 503 and 422 errors before any text; `error` event after text; `ApiUnavailable` on connection error and timeout (MockTransport); `X-Request-ID` sent; closing mid-stream closes the response; `config()`/`context()` against `TestClient(app)`

## 4. Chat on the API

- [x] 4.1 Replace the service, settings and catalog imports in `streamlit_app.py` with `api_client`; load `ChatSettings` once per run, configure logging from it once per process, build the `EstimatorClient` from `make_http_client()`
- [x] 4.2 `stream_reply()`: stream through `client.stream_estimation()` into `st.write_stream`, build the metrics with `metrics_from_response(done, created_at)` (same keys as today, `failed_checks` from `validation.checks`), keep the partial-text and interruption handling, bind and log the request ID
- [x] 4.3 Validation from the API: remove `validate_transcription()`; turn a 422 for `transcription` into the same Spanish warnings (`invalid` reply), other 422s into "configuración no soportada"
- [x] 4.4 Errors: rewrite `_error_message()` for `ApiError`/`ApiUnavailable` per the design table; log `ui_estimation_failed` with `status_code`, `reason`, `partial`, `request_id`
- [x] 4.5 Options from `/config`: providers, models of the selected provider (reset on provider change), fallback order caption, configured provider/model caption, `cache_enabled`; neutral caption about providers without a key; warning in place of the selectors when `/config` fails (unreachable or 500 detail); remove `model_choices()`
- [x] 4.6 Context from `/context`: system prompt for the selected `use_examples`, examples; "could not be loaded" notes when it fails
- [x] 4.7 Update the module docstring (API-only, how to run both processes)

## 5. Chat tests

- [x] 5.1 In `tests/test_streamlit_app.py`, add a fixture patching `api_client.make_http_client` to return `TestClient(app)` and use it in every test that sends or loads data; keep the LLM-call assertions (system prompt, user message, model) end to end
- [x] 5.2 Adapt the tests that relied on the service: interruption (the HTTP response is closed and the note stored), validation (422 → warning, no LLM call), missing key (API 500 detail in the options and the reply), errors (503 before the stream, `error` event partway, incomplete), options (from `/config`, neutral no-key caption), metrics (timings from `done`), cache and fallback captions
- [x] 5.3 New tests: page renders with the API down (warnings with the URL, toggles shown), message while the API is down (error reply, chat usable), no `app.services`/`app.config`/`app.model_catalog` import and no `EstimationRequest` validation in `streamlit_app.py`, no key read by the chat

## 6. CI, template and docs

- [x] 6.1 CI: the chat UI step gets `ESTIMATOR_API_BASE_URL=http://localhost:8000` and no API keys, runs while the API from the service smoke test is up; update the workflow comment; extend `tests/test_ci_workflow.py` to check the chat step has no key variable
- [x] 6.2 `.env.example`: add `ESTIMATOR_API_BASE_URL` (empty, with a comment: chat only, default `http://localhost:8000`); check the template tests still pass
- [x] 6.3 README (Spanish): chat section (start the API first, `ESTIMATOR_API_BASE_URL`, keys only in the API, validation and errors from the API, what the sidebar shows when the API is down), configuration table, timings in the response example, structure (`api_client.py`), status table
- [x] 6.4 CLAUDE.md: project summary, commands (chat needs the API), target architecture (`api_client.py`, `streamlit_app.py` description), request flow (chat over HTTP, timings in the response)

## 7. Verification

- [x] 7.1 `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .` pass
- [x] 7.2 Live check by the user: API and chat running; an estimation streams with metrics, report and options as before; a cache hit and a bypass; switching provider/model; a too-short message warns; sending a new message mid-stream interrupts it and the API logs `estimation_cancelled`; stopping the API shows the "API no disponible" warnings and the chat recovers when it is back
