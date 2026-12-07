# Proposal

## Why

The Streamlit chat still imports the LLM service, the settings and the model catalog, and runs every estimation in its own process. So it needs the API keys, it duplicates logic the API already owns (validation, model lists, fallback order), and it is not using the API the way any other frontend would.

`add-estimate-stream-endpoint` added what a client needs:

- `POST /api/v1/estimate/stream` (SSE);
- `GET /api/v1/config`;
- `GET /api/v1/context`.

This change makes the chat a plain HTTP client of those endpoints, as in the course's `session_3_live`.

## What Changes

- **API client:**
  - New `api_client.py` at the repository root, next to `streamlit_app.py`. It holds `ChatSettings` (`ESTIMATOR_API_BASE_URL`, `APP_ENV`, `LOG_LEVEL`) and `EstimatorClient`.
  - The client uses httpx. Its methods are `config()`, `context()` and `stream_estimation()`; the last one parses the SSE events and handles HTTP errors before the stream and `error` events during it.
  - It sends an `X-Request-ID` per estimation.
  - The httpx client is injectable, so tests can use `TestClient(app)`.
- **The chat becomes API-only.** `streamlit_app.py` no longer imports `app.services`, `app.config` or `app.model_catalog`. It keeps importing:
  - `app.report`, for the HTML reports;
  - `app.schemas.limits`, a new dependency-free module holding the length constants used in its messages (moved out of `app.schemas.estimation`, which imports the service and LiteLLM);
  - `app.logging_config`.

  **BREAKING (local use):** the API must be running for the chat to work (`uv run uvicorn app.main:app`).
- **API keys stay in the API process.** The chat reads only `ESTIMATOR_API_BASE_URL` (default `http://localhost:8000`), `APP_ENV` and `LOG_LEVEL`, from `.env` or the environment.
- **Sidebar data from the API:**
  - `GET /api/v1/config` fills the options: providers, models with the default first, fallback order, and whether the cache is configured.
  - `GET /api/v1/context` fills the system prompt and the CAG examples.
  - When the API cannot be reached, or answers that it is misconfigured, the sidebar says so and the page still renders.
- **Validation by the API only.** The local `EstimationRequest` check is removed; the API's 422 is turned into the same Spanish messages as today. The level-1 brief asks for local validation; dropping it was a deliberate decision taken while exploring.
- **Metrics and reports from the `done` event.** The stored metrics summary (the same dict as today, so reports and the sidebar do not change) is built from the `EstimationResponse` JSON in `done`.
- **Timings in the response.** `EstimationResponse` gains `llm_duration_ms` and `first_token_ms`, the service's own measurements, so the chat keeps showing them. This is additive and also returned by `POST /api/v1/estimate`.
- **Interruption.** When Streamlit stops a run mid-stream, the chat closes the HTTP response. The API then closes the provider stream and logs `estimation_cancelled`, as the stream endpoint already guarantees.
- **Errors.** HTTP errors and `error` events are shown with the same Spanish explanations as today, plus connection errors and timeouts ("API no disponible en …").
- **Dependencies:** `httpx` is declared in the `ui` group. It was only a transitive dependency before.
- **CI, docs and template:**
  - The chat's CI smoke test starts after uvicorn and gets `ESTIMATOR_API_BASE_URL` instead of dummy keys.
  - README and CLAUDE.md explain how to run both processes.
  - `.env.example` gains `ESTIMATOR_API_BASE_URL`.

## Capabilities

### New Capabilities

None: the client is part of the chat (`streamlit-chat`).

### Modified Capabilities

- `streamlit-chat`:
  - The chat calls the API instead of the service.
  - New requirements: the API client, and the chat's behaviour when the API is unreachable.
  - Modified requirements:
    - entry point;
    - one transcription, one estimation;
    - validation, now by the API;
    - configuration, now `ESTIMATOR_API_BASE_URL` and no keys;
    - errors;
    - CAG context sidebar, now from `/context`;
    - metrics, now from `done`;
    - options, now from `/config`.
- `estimate-endpoint`: the response gains `llm_duration_ms` and `first_token_ms`.
- `estimate-stream-endpoint`: the `done` event's field list includes the two timings.
- `ci-pipeline`: the chat smoke test runs against the started API, without API keys.
- `project-structure`: `httpx` is declared in the `ui` dependency group.

## Impact

- **Code:**
  - `streamlit_app.py` is largely rewired.
  - New `api_client.py`.
  - `app/schemas/estimation.py` gets the two timing fields; the length limits move to `app/schemas/limits.py` (re-exported).
- **API:** additive response fields on `POST /api/v1/estimate` and in the `done` event. No route changes.
- **Tests:**
  - `tests/test_streamlit_app.py` runs the chat against `TestClient(app)` with `_completion` faked, so the suites stay end to end and offline.
  - New `tests/test_api_client.py`.
  - An interruption test checks that the chat closes the HTTP response. The server-side cancellation is already covered by the stream endpoint's live test.
- **Running locally:** two processes: `uv run uvicorn app.main:app`, then `uv run streamlit run streamlit_app.py`. Compose still runs only the API and Redis.
- **Security:** the chat process no longer loads any API key. The API's error details are already free of secrets.
