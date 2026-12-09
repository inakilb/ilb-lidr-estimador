# Spec

## Purpose

Defines the automated validation of the project: the offline pytest suite (no LLM calls, no keys, isolated from `.env`), the folder-structure checks, and the GitHub Actions workflow with its locked install, `requirements.txt` check, smoke tests of the running service and of the Streamlit chat UI, and optional manual live check.

## Requirements

### Requirement: Offline test suite

The repository SHALL contain a `tests/` suite, runnable with `uv run pytest` from the repository root, that checks the behavior defined in the main specs (`project-structure`, `app-config`, `estimation-examples`, `llm-estimation-service`, `estimate-endpoint`, `fastapi-app`, `streamlit-chat`) and the sample transcriptions. The suite SHALL make no network calls to LLM providers and SHALL need no real API keys. It SHALL NOT read the developer's `.env` file.

#### Scenario: Suite passes without secrets

- **WHEN** `uv run pytest` runs in an environment with no `.env` and no API keys
- **THEN** all tests pass and no request is sent to any LLM provider

#### Scenario: Local .env ignored

- **WHEN** the developer's `.env` sets values such as `LLM_PROVIDER` or `LLM_MODEL`
- **THEN** the test results are the same as without it

### Requirement: Folder structure validated

The test suite SHALL fail when any path of the course layout is missing:

- `app/__init__.py`, `app/main.py`, `app/config.py`;
- `app/routers/__init__.py`, `app/routers/estimations.py`;
- `app/services/__init__.py`, `app/services/llm_service.py`;
- `app/prompts/__init__.py`, `app/prompts/loader.py`, `app/prompts/estimation/v1/system.j2`, `app/prompts/estimation/v1/user.j2`, `app/prompts/estimation/v1/examples.j2`;
- `.env.example`, `.gitignore`, `pyproject.toml`, `README.md`.

It SHALL also fail when `.env` is not ignored by git, or when `.env.example` contains a non-empty value. Additional files and folders SHALL NOT make it fail.

#### Scenario: Missing required file

- **WHEN** a required path such as `app/services/llm_service.py` does not exist
- **THEN** the structure test fails and names the missing path

#### Scenario: Extra folders allowed

- **WHEN** the repository contains extra folders such as `transcripciones/` or `openspec/`
- **THEN** the structure test passes

### Requirement: Continuous integration workflow

The repository SHALL contain a GitHub Actions workflow, `.github/workflows/ci.yml`, triggered on pushes and pull requests. On a Linux runner it SHALL:

1. install the locked dependencies with uv (`uv sync --locked`), using Python 3.11;
2. check that `requirements.txt` matches the export of `uv.lock`;
3. run the test suite;
4. run a smoke test against the real application started with `uvicorn`.

Any failing step SHALL fail the workflow.

#### Scenario: Lock and requirements out of sync

- **WHEN** `requirements.txt` differs from `uv export --no-hashes --no-emit-project --no-dev --format requirements-txt`
- **THEN** the workflow fails at that step

#### Scenario: Failing test

- **WHEN** any test fails
- **THEN** the workflow fails

### Requirement: Smoke test of the running service

The workflow SHALL start the application with `uvicorn app.main:app`, using dummy API keys supplied through environment variables, and SHALL check:

- `GET /health` returns 200 with `status` `ok`;
- `GET /docs` returns 200;
- `POST /api/v1/estimate` with `transcripciones/vacia.json` returns 422;
- `POST /api/v1/estimate/stream` with `transcripciones/vacia.json` returns 422;
- `GET /api/v1/config` returns 200 with the configured provider;
- `GET /api/v1/context` returns 200.

These checks SHALL make no LLM call. The server SHALL be stopped at the end of the job.

#### Scenario: Service starts and answers

- **WHEN** the smoke-test step runs
- **THEN** `/health` reports `ok`, `/docs` answers 200, and the empty transcription is rejected with 422

#### Scenario: New endpoints answer

- **WHEN** the smoke-test step runs
- **THEN** the stream route rejects the empty transcription with 422, `/api/v1/config` answers 200 with the provider set in the job's environment, and `/api/v1/context` answers 200

### Requirement: Optional live check

The workflow SHALL offer a live check that runs only when started manually with the `live` input enabled. It SHALL NOT run on pushes or pull requests. It SHALL use the `ANTHROPIC_API_KEY` repository secret, run the service with `APP_ENV=production` (JSON logs), and send `transcripciones/curso-landing.json` to it.

A checker script, `scripts/check_live_estimation.py`, SHALL then verify the response, the evaluation and the server log, and fail the job with a message naming the problem when:

- the response is not 200, has an empty `estimation`, or lacks the `X-Request-ID` header;
- `validation` is missing or null, `validation.is_estimation` is false, or `validation.score` is below `min_score`, a workflow input that defaults to `0.8`;
- a server log line after uvicorn's own startup lines is not JSON;
- there is not exactly one `estimation_generated` event whose `request_id` equals the response's `X-Request-ID`, with `provider_request_id`, `cost_usd` and `llm_duration_ms`;
- there is no `estimation_evaluated` event;
- the API key or the transcription text appears in the server log.

A score at or above `min_score` but below 1.0 SHALL pass with a GitHub warning annotation listing the evaluation issues.

The checker SHALL write a job summary with the model, the model snapshot, the token counts, the cost, the LLM duration, the score, the failed checks, the request ID and the provider request ID. The server log SHALL always be printed, whether the job passes or fails.

#### Scenario: Not run automatically

- **WHEN** the workflow is triggered by a push or a pull request
- **THEN** the live check is skipped

#### Scenario: Manual live run

- **WHEN** the workflow is dispatched manually with `live` enabled and the secret configured
- **THEN** the live check gets a 200 response with a non-empty estimation and a passing evaluation, finds the JSON events with the same request ID as the response header, and writes the job summary

#### Scenario: Evaluation below the minimum

- **WHEN** the live estimation's `validation.score` is below `min_score`, or `is_estimation` is false
- **THEN** the job fails and the message lists the score and the evaluation issues

#### Scenario: Imperfect but acceptable estimation

- **WHEN** the score is at least `min_score` but below 1.0
- **THEN** the job passes and a warning annotation lists the evaluation issues

#### Scenario: Log problems detected

- **WHEN** the server log has a non-JSON line after startup, lacks the `estimation_generated` event for the response's request ID, or contains the API key or the transcription text
- **THEN** the job fails with a message naming the problem

### Requirement: Live checker tested offline

`tests/test_live_check.py` SHALL exercise `scripts/check_live_estimation.py` with synthetic responses, headers and logs, with no network and no keys. It SHALL cover a passing run (including the job summary) and each failure condition of the live check.

#### Scenario: Checker regression caught offline

- **WHEN** the checker stops detecting one of the failure conditions, for example a log line that contains the API key
- **THEN** `uv run pytest` fails

### Requirement: Pinned actions on a supported runtime

Every `uses:` in `.github/workflows/ci.yml` SHALL reference the action by a full 40-character commit SHA, followed on the same line by a comment with the release it corresponds to (`# vX.Y.Z`). When actions are updated, the chosen releases SHALL run on a Node.js runtime that GitHub hasn't deprecated, so runs show no runtime deprecation warnings. A test SHALL enforce the pinning format.

#### Scenario: Action referenced by a tag

- **WHEN** a workflow step uses `actions/checkout@v7` or any reference that isn't a full commit SHA with a version comment
- **THEN** `uv run pytest` fails, naming the line

#### Scenario: Run without runtime deprecation warnings

- **WHEN** the workflow runs on GitHub after the update
- **THEN** no job shows a "Node.js 20 is deprecated" annotation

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
