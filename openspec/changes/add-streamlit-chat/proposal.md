# Proposal

## Why

Session 3 asks for a conversational web interface on top of the estimator. Today the only way to get an estimation is to call `POST /api/v1/estimate` with curl, Postman or Swagger. Level 1 of the exercise (required) is a Streamlit chat where the user pastes a meeting transcription and gets the estimation back as an assistant message, reusing the project's LLM logic and the same CAG system prompt.

## What Changes

- **New `streamlit_app.py` at the repository root**, run with `streamlit run streamlit_app.py`. It is a chat (`st.chat_message`, `st.chat_input`):
  - each user message is one transcription and gets **one independent estimation**: the app calls `generate_estimation()` from `app/services/llm_service.py`, so the system prompt (expert estimator role + every `ESTIMATION_EXAMPLES` entry) is the same as the endpoint's;
  - earlier turns are **not** sent to the LLM. `st.session_state` only keeps the conversation on screen for the browser session, so several transcriptions can be estimated one after another;
  - the input is checked against the endpoint's limits (`EstimationRequest`: at least 50 characters after trimming, at most 50,000) before any LLM call;
  - configuration and LLM errors are shown with `st.error` and a readable message. No traceback, no secret and no transcription text is shown or logged.
- **Keys come from `.env` through `app/config.py`** (`get_settings()`), as for the API. Nothing is hard-coded and no second secrets mechanism (`st.secrets`) is added. `.streamlit/secrets.toml` is still gitignored as a safeguard.
- **Logging**: the app configures structlog with the same `APP_ENV`/`LOG_LEVEL` settings, so the service's events (`estimation_generated`, `estimation_evaluated`, ...) are also written when the UI is used.
- **Dependency**: `streamlit` goes into a `ui` dependency group that uv installs by default (`uv add --group ui streamlit`, `default-groups = ["dev", "ui"]`, `requirements.txt` re-exported). `uv sync` and `pip install -r requirements.txt` both install the UI. The Docker image, which runs only the API, installs with `--no-default-groups` and stays at its current size: as a runtime dependency, Streamlit (with pyarrow, pandas and numpy) took it from 229 MB to 1 GB.
- **Tests**: offline tests of the app with `streamlit.testing.v1.AppTest` and the existing fake LLM clients.
- **CI**: the `test` job also starts `streamlit run streamlit_app.py` with dummy keys and checks Streamlit's health endpoint (no LLM call).
- **Docs**: README (Spanish) gets a section on the chat UI; CLAUDE.md gets the new file, the command and the `feature/sesion-03` branch; the `openspec/config.yaml` context is updated for session 3.

Out of scope, each planned as its own change: streaming the answer (`add-streaming-estimation`), the CAG sidebar with prompt, examples and call metrics (`add-cag-sidebar`), and request options in the UI plus downloadable HTML reports (`add-estimation-report`).

## Capabilities

### New Capabilities

- `streamlit-chat`: the Streamlit chat interface: how it is started, the one-transcription-one-estimation conversation kept in the session, input validation, reuse of the LLM service and its system prompt, configuration from `.env`, error display and secrecy.

### Modified Capabilities

- `project-structure`: "Declared dependencies" also requires `streamlit`, in a default `ui` dependency group.
- `docker-support`: "Container image" installs with `--no-default-groups` instead of `--no-dev`, so Streamlit stays out of the image.
- `ci-pipeline`: "Offline test suite" also covers `streamlit-chat`; a new requirement adds a smoke test of the Streamlit app in the `test` job.

## Impact

- New: `streamlit_app.py`, `.streamlit/config.toml` (headless, no usage stats, no error details on the page), `tests/test_streamlit_app.py`.
- Changed: `pyproject.toml`, `uv.lock`, `requirements.txt` (streamlit and its dependencies), `Dockerfile` (`--no-default-groups`), `.github/workflows/ci.yml` (`test` job), `.gitignore` (`.streamlit/secrets.toml`), `.dockerignore` (UI files stay out of the API image), README.md, CLAUDE.md, `openspec/config.yaml`.
- The API (`app/`) is unchanged. The Docker image still runs only the API and does not include Streamlit.
- Cost: none in tests and CI. Each estimation made from the UI costs the same as one API call.
