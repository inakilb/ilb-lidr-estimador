# Spec

## MODIFIED Requirements

### Requirement: Smoke test of the chat UI

The `test` job SHALL start the Streamlit app with `streamlit run streamlit_app.py` in headless mode while the API started for the service smoke test is still running, with `ESTIMATOR_API_BASE_URL` pointing at it and no API keys in the chat's environment. It SHALL check that Streamlit's health endpoint (`/_stcore/health`) answers 200 and that the page (`/`) answers 200. The check SHALL make no LLM call, and the API and the app SHALL be stopped at the end of the job.

#### Scenario: UI starts

- **WHEN** the UI smoke-test step runs
- **THEN** `/_stcore/health` and `/` answer 200

#### Scenario: UI fails to start

- **WHEN** `streamlit run streamlit_app.py` exits or does not answer within 30 seconds
- **THEN** the workflow fails and shows the Streamlit log

#### Scenario: No keys for the chat

- **WHEN** the chat UI step's environment is read
- **THEN** it sets `ESTIMATOR_API_BASE_URL` and no API key variable
