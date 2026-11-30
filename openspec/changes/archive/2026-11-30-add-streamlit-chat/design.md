# Design

## Context

The estimator is a FastAPI service. `app/services/llm_service.py` holds everything needed to estimate: the system prompt (`build_system_prompt()`, role + `ESTIMATION_EXAMPLES`), the user message, the Anthropic and OpenAI calls with prompt caching, error mapping (`LLMServiceError` and subclasses), cost, structured logs and the automatic evaluation. All of it goes through `generate_estimation(transcription, settings, ...)`, which returns an `EstimationResult`. Settings come from `.env` through `app.config.get_settings()`; an invalid configuration raises a pydantic `ValidationError`, and `describe_config_error()` turns it into field names and messages without values.

Session 3 adds a Streamlit chat (`streamlit_app.py`, fixed name, at the root) on top of it. This change covers level 1 of the brief: a non-streaming chat. Levels 2 and 3 and the HTML report are later changes, and the design should leave room for them.

## Goals / Non-Goals

**Goals:**

- A chat where every pasted transcription gets one estimation made with exactly the endpoint's prompt.
- Reuse the service as-is: no second copy of the prompt, of the provider calls or of the error handling.
- Keys only from `.env` / environment, as for the API.
- Offline tests and a CI smoke test, like the rest of the project.

**Non-Goals:**

- Streaming (change `add-streaming-estimation`).
- Sidebar with the prompt, the examples and the call metrics (change `add-cag-sidebar`).
- Request options in the UI and HTML reports (change `add-estimation-report`).
- Multi-turn conversations (follow-up questions about an estimation): not asked for, and it would change the CAG prompt contract.
- Running the UI in Docker or deploying it.
- Authentication: the UI is for local use, like the API today.

## Decisions

### 1. The UI calls the service in process, not the HTTP API

`streamlit_app.py` imports `generate_estimation` and calls it directly.

- The brief asks to reuse the project's LLM call logic, and the course runs only `streamlit run streamlit_app.py`. Calling the API would also require starting uvicorn.
- Streaming (change 2) needs a generator from the service. Over HTTP it would need a new SSE endpoint and a client.
- Alternative considered: `httpx` against `POST /api/v1/estimate`. That would give one deployment for both UIs, but it adds a second process and an `API_URL` setting. Rejected for now. The service layer already isolates the logic, so an HTTP client could be added later without changing the service.

### 2. One transcription, one estimation; history only on screen

`st.session_state.messages` is a list of dicts `{"role": "user" | "assistant", "content": str, "kind": "estimation" | "error" | "invalid"}`. It is redrawn on every rerun. Only the new message is passed to `generate_estimation()`.

- This matches the course's simple chat and the endpoint, so a UI estimation and an API estimation of the same text are comparable.
- `kind` lets error replies be redrawn with `st.error` after a rerun. Later changes add per-reply metadata (result, options) to the same dict without changing its shape.

### 3. Validation through `EstimationRequest`

The app builds `EstimationRequest(transcription=text)` and catches `pydantic.ValidationError`. It then shows a Spanish message built from `MIN_TRANSCRIPTION_CHARS` and `MAX_TRANSCRIPTION_CHARS`, without echoing the input.

- The limits stay defined once, in `app/schemas/estimation.py`.
- Alternative: checking `len(text.strip())` in the app. Rejected because it duplicates the rule.

### 4. Settings read lazily, per submission

`get_settings()` is called when a transcription is submitted, not at import. A `ValidationError` there is shown with `st.error` and `describe_config_error()`.

- The page renders even with a broken `.env`, the same idea as `/health` reporting `degraded` instead of a failed startup. The CI smoke test can also start the app without a real key.
- `get_settings()` is `lru_cache`d, so a change to `.env` needs a restart. This is the same as for the API, and the README says so.
- No `st.secrets`: the brief accepts `.env`, and one source of keys avoids two configurations drifting. `.streamlit/secrets.toml` is still added to `.gitignore` in case someone creates one.

### 5. Logging configured once per process

Streamlit reruns the script on every interaction, so the app calls `configure_logging(settings.app_env, settings.log_level)` behind `@st.cache_resource`. That runs once per process and only when the settings are valid. The service's events (`llm_request_started`, `estimation_generated`, `estimation_evaluated`, `llm_request_failed`) then appear in the terminal running Streamlit. The app adds one event of its own, `ui_estimation_failed`, with only `error_type`: the service has already logged the details, and nothing else is needed.

There is no request ID middleware in Streamlit. A UI request therefore logs without `request_id`. This is acceptable for a local UI, and noted under risks.

### 6. Errors mapped to short Spanish messages

| Exception | Message shown |
| --- | --- |
| `ValidationError` from settings | "Configuración no válida: …" + `describe_config_error()` |
| `LLMUpstreamError` with `retryable=True` | "El proveedor del LLM no está disponible ahora mismo. Vuelve a intentarlo." + message |
| `LLMUpstreamError` with `retryable=False` | "Error del proveedor del LLM." + message |
| `IncompleteEstimationError` | "El modelo no devolvió una estimación completa." + message |
| `UnsupportedProviderError` / `UnsupportedModelError` | "Configuración no soportada." + message |

Service messages are already safe for the HTTP API (no keys, no transcription), so they can be shown as they are. Any other exception propagates to Streamlit and is a bug. The app sets `client.showErrorDetails` to `"none"` in a repo-tracked `.streamlit/config.toml`, so even then no traceback reaches the page. That file also sets `server.headless = true` and turns off usage stats.

### 7. Code layout: a thin script with testable functions

`streamlit_app.py` keeps the page code at the bottom and a few pure functions above it: `validate_transcription(text) -> str | None` (error message or None) and `estimate(text) -> dict` (the message dict for the reply). Tests use `streamlit.testing.v1.AppTest.from_file("streamlit_app.py")`. They submit through `at.chat_input[0].set_value(...).run()` with the existing `fake_anthropic` fixture and `isolated` (no `.env`), and assert on `at.chat_message`, `at.error` and the calls the fake client recorded.

- `AppTest` runs the script in the test process, so the monkeypatched `_anthropic_client` applies.
- The settings come from environment variables set with `monkeypatch.setenv` (fake key). The app calls `get_settings()`, and `isolated` clears its cache.

### 8. Dependency and image

`streamlit` (1.67, Python 3.11 or newer) goes into a `ui` dependency group, and `[tool.uv] default-groups = ["dev", "ui"]`:

- `uv sync` installs it, and `uv export --no-dev` keeps it in `requirements.txt`, so `pip install -r requirements.txt` installs the UI too (checked: `--no-dev` drops only `dev`);
- the Dockerfile installs with `uv sync --locked --no-default-groups --no-install-project` (it used `--no-dev`), so the image gets neither the dev tools nor Streamlit. `.dockerignore` also excludes `streamlit_app.py` and `.streamlit/`.

Found during apply: as a plain runtime dependency, Streamlit and its dependencies (pyarrow, pandas, numpy) took the API image from 229 MB to 1 GB, for code the image never runs. With the group, the image is back to 229 MB.

- Alternative: a runtime dependency, accepting a 1 GB image. Rejected because of the size, for nothing in return.
- Alternative: an optional extra (`[project.optional-dependencies]`). Rejected because `requirements.txt` would leave it out unless exported with `--extra`, and the project has no build backend to install extras from.

### 9. CI smoke test

In the `test` job, after the API smoke test:

```bash
uv run streamlit run streamlit_app.py --server.port 8501 --server.headless true > streamlit.log 2>&1 &
```

The step polls `/_stcore/health` for up to 30 s, then checks that `/` answers 200. It uses dummy keys, `streamlit.log` is shown on failure, and the process is killed in an `always()` step. Rendering the chat needs a browser session, so this test only proves that the app process starts. Behavior is covered by the `AppTest` tests.

## Risks / Trade-offs

- [The `AppTest` API changes between Streamlit versions] → The version is pinned by `uv.lock`, and the tests use only the documented `chat_input`, `chat_message`, `error` and `markdown` accessors.
- [A long LLM call blocks the script run; the page shows "Running…" with no feedback] → An `st.spinner("Generando la estimación…")` is shown during the call. Change 2 (streaming) removes the wait.
- [No `request_id` in UI log events] → Accepted for local use. If the UI becomes shared, a request ID can be bound with `structlog.contextvars` per submission (could be done in change 2).
- [`default-groups` is uv-specific: a plain `uv sync --no-dev` (Docker before this change) would still install `ui`] → The Dockerfile uses `--no-default-groups`, and `tests/test_docker.py` checks that flag.
- [Anyone who can reach the Streamlit port can spend the API key] → Streamlit listens locally by default. The README says the UI is for local use, and API key auth is already a planned future change.

## Migration Plan

Additive. Nothing changes for the API, the Docker image or the existing CI checks. Rollback means deleting `streamlit_app.py`, `.streamlit/config.toml` and the test, and removing the dependency.

## Open Questions

None.
