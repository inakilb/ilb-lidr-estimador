# Spec

## MODIFIED Requirements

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
