# Proposal

## Why

The Streamlit chat imports the service and calls `stream_estimation()` in process. So it needs the API keys and the whole `app.services` package, and it is not using the API the way any other frontend would. The course's `session_3_live` serves the streamed estimation over HTTP as Server-Sent Events (SSE), and its chat is a plain HTTP client.

This change is the first of two:

1. This change adds the HTTP side: a streaming endpoint plus the read-only data the chat's sidebar needs. All of it can be used and checked with `curl`.
2. A follow-up change, `chat-uses-api`, turns the chat into a client of these endpoints.

## What Changes

- **New `POST /api/v1/estimate/stream`.**
  - It takes the same request body as `POST /api/v1/estimate` and streams the estimation as SSE events:
    - `token` events: `{"text": ...}`;
    - a final `done` event: the full `EstimationResponse`, the same body `POST /estimate` returns;
    - or a final `error` event: `{status_code, detail, retryable, reason}`.
  - Failures known before the first token are normal HTTP errors, with the same status codes and `detail` as `POST /estimate`. This covers validation, unknown model, unconfigured provider, and a provider failure once the fallback list runs out. An `error` event is used only once text has been sent.
  - When the client disconnects, the provider stream is closed: `estimation_cancelled` is logged and nothing is cached.
  - The response cache, the provider fallback and the request options work as they do for `POST /estimate`.
- **New `GET /api/v1/config`.** It returns:
  - the configured provider and model;
  - the providers that have an API key, each with its default model, its catalog models and its fallback order;
  - whether the response cache is configured.

  It never returns a key or a key variable name.
- **New `GET /api/v1/context`.** It returns the two system prompt variants (with and without the CAG examples) and the examples, the same text the LLM receives.
- **New runtime dependency `sse-starlette`**, the library the course uses. A spike showed why it is needed: FastAPI 0.165's built-in `EventSourceResponse` never closes the generator when the client disconnects, so the provider would keep generating and charging, while `sse-starlette` closes it within one delta.
- **CI and docs.** The CI smoke test also checks the new endpoints without any LLM call. The README documents them with `curl -N` examples.
- **Chat unchanged.** The Streamlit chat keeps working in process until `chat-uses-api`.

## Capabilities

### New Capabilities

- `estimate-stream-endpoint`: `POST /api/v1/estimate/stream`. It covers the SSE event protocol, the errors before the stream (HTTP) and during it (`error` event), closing on disconnect, and parity with `POST /estimate` (options, cache, fallback, request ID).
- `config-endpoints`: `GET /api/v1/config` (providers, models, fallback order, cache configured) and `GET /api/v1/context` (system prompts and CAG examples). Both are read-only, make no LLM call and expose no secrets.

### Modified Capabilities

- `fastapi-app`: the application also mounts the config router under `/api/v1`.
- `project-structure`: `sse-starlette` is a declared runtime dependency.
- `ci-pipeline`: the smoke test of the running service also checks `GET /api/v1/config`, `GET /api/v1/context` and the 422 of the stream endpoint for an empty transcription.
- `structured-logging`: `estimation_failed` also carries `streamed` (HTTP error or `error` event), and is logged at ERROR with the traceback for an unexpected exception during a stream.

## Impact

- **Code:**
  - `app/routers/estimations.py` gets the stream route. The HTTP error mapping is shared with `POST /estimate`.
  - New `app/routers/config.py`.
  - `app/main.py` includes the new router.
  - `app/schemas/estimation.py` gets the event schemas.
  - New `app/schemas/config.py` holds the config and context schemas.
  - `app/services/llm_service.py` gets a small helper giving each provider's models in display order.
- **API:**
  - Three new routes.
  - `POST /api/v1/estimate` and `GET /health` do not change.
- **Dependencies:**
  - `sse-starlette` in `pyproject.toml` and `uv.lock`, with `requirements.txt` re-exported with hashes.
  - It is a runtime dependency, so the API Docker image includes it.
- **Tests:**
  - New test modules for the stream endpoint and the config endpoints, using the `_completion` seam as today.
  - One cancellation test against a real uvicorn server, because Starlette's `TestClient` does not simulate a disconnect.
- **CI:** smoke test steps. **Docs:** README.
- **Security:**
  - No new secrets.
  - The new endpoints are public like `POST /estimate`. The planned API key auth change will cover them too.
