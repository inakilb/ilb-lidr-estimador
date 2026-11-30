# Spec

## MODIFIED Requirements

### Requirement: Offline test suite

The repository SHALL contain a `tests/` suite, runnable with `uv run pytest` from the repository root, that checks the behavior defined in the main specs (`project-structure`, `app-config`, `estimation-examples`, `llm-estimation-service`, `estimate-endpoint`, `fastapi-app`, `streamlit-chat`) and the sample transcriptions. The suite SHALL make no network calls to LLM providers and SHALL need no real API keys. It SHALL NOT read the developer's `.env` file.

#### Scenario: Suite passes without secrets

- **WHEN** `uv run pytest` runs in an environment with no `.env` and no API keys
- **THEN** all tests pass and no request is sent to any LLM provider

#### Scenario: Local .env ignored

- **WHEN** the developer's `.env` sets values such as `LLM_PROVIDER` or `LLM_MODEL`
- **THEN** the test results are the same as without it

## ADDED Requirements

### Requirement: Smoke test of the chat UI

The `test` job SHALL start the Streamlit app with `streamlit run streamlit_app.py` in headless mode, using dummy API keys supplied through environment variables, and SHALL check that Streamlit's health endpoint (`/_stcore/health`) answers 200 and that the page (`/`) answers 200. The check SHALL make no LLM call, and the app SHALL be stopped at the end of the job.

#### Scenario: UI starts

- **WHEN** the UI smoke-test step runs
- **THEN** `/_stcore/health` and `/` answer 200

#### Scenario: UI fails to start

- **WHEN** `streamlit run streamlit_app.py` exits or does not answer within 30 seconds
- **THEN** the workflow fails and shows the Streamlit log
