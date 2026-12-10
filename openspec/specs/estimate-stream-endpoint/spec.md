# Spec

## Purpose

Defines `POST /api/v1/estimate/stream`: the estimation streamed as Server-Sent Events with `sse-starlette` (`token`, `done` with the full `EstimationResponse`, `error`), the same request, options, cache and fallback as `POST /api/v1/estimate`, normal HTTP errors before the first token and an `error` event after it, the provider stream closed when the client disconnects, logging and OpenAPI documentation.

## Requirements

### Requirement: Streaming estimation route

The estimations router SHALL serve `POST /api/v1/estimate/stream`. The route SHALL:

- accept the same request body as `POST /api/v1/estimate` (`EstimationRequest`: `description`, the required `project_type`, `detail_level` and `output_format`, and the optional `use_examples`, `evaluate`, `use_cache`, `provider` and `model`), with the same validation;
- generate the estimation with `stream_estimation()` from the same settings dependency;
- answer with a `text/event-stream` response of Server-Sent Events.

Request options, the response cache and the provider fallback SHALL behave as they do for `POST /api/v1/estimate`. A cache hit SHALL stream the stored estimation as token events and report the hit in `done`. A fallback answer SHALL report `fallback` in `done`.

#### Scenario: Streamed estimation

- **WHEN** a client sends `POST /api/v1/estimate/stream` with a valid body and the provider streams three text deltas
- **THEN** the response is 200 with content type `text/event-stream`, carrying three `token` events with the deltas in order and then one `done` event

#### Scenario: Same validation as the non-streaming route

- **WHEN** a client sends `POST /api/v1/estimate/stream` with an empty body, a body without the prompt parameters, or a description shorter than 50 characters after trimming
- **THEN** the response is 422 with the same body `POST /api/v1/estimate` returns for that request, and no LLM call is made

#### Scenario: Options passed through

- **WHEN** a client sends `"use_examples": false, "evaluate": false, "provider": "openai"` with an OpenAI key configured
- **THEN** the call uses the OpenAI default model and the prompt without examples, and the `done` event has `use_examples` false and `validation` null

#### Scenario: Cache hit streamed

- **WHEN** the same request is sent twice with a response cache configured
- **THEN** the second stream carries the stored estimation as token text, makes no LLM call, and its `done` event has `cache.status` `hit`

#### Scenario: Parameters in the done event

- **WHEN** a stream is requested with `project_type` `website`, `detail_level` `medium` and `output_format` `phases_table`
- **THEN** its `done` event has those three values and `prompt_version` `v2`

### Requirement: Event protocol

Every event SHALL have an `event` name and a JSON `data` payload:

- `token`: `{"text": "<delta>"}`, one per text delta, in order. Concatenating the `text` values SHALL give the final estimation.
- `done`: the full `EstimationResponse` as JSON, the same fields and values `POST /api/v1/estimate` would return for the result (`estimation`, `model`, `provider`, `usage`, `estimated_cost_usd`, `generated_at`, `use_examples`, `llm_duration_ms`, `first_token_ms`, `validation`, `cache`, `fallback`), with `first_token_ms` set for the streamed call.
- `error`: `{"status_code": <int>, "detail": "<message>", "retryable": <bool>, "reason": "<reason>"}`.

`done` and `error` SHALL be terminal: exactly one of them ends a stream that was not cancelled, and the response closes after it. Keep-alive comments MAY be sent while the provider is silent. Clients SHALL ignore them.

#### Scenario: Text survives newlines

- **WHEN** a delta contains newlines (for example `"| Tarea | Horas |\n|---|---|\n"`)
- **THEN** the `token` event's `data` is one JSON line, and decoding it returns the delta unchanged

#### Scenario: Done carries the full response

- **WHEN** a stream ends normally
- **THEN** the `done` event's data validates as `EstimationResponse`, and its `estimation` equals the concatenated token text

#### Scenario: Nothing after the terminal event

- **WHEN** a `done` or `error` event has been sent
- **THEN** no further event follows and the response ends

#### Scenario: Stream timings in done

- **WHEN** a stream that called the LLM ends normally
- **THEN** the `done` event has `llm_duration_ms` and `first_token_ms` as numbers

### Requirement: Errors before the first token

The route SHALL wait for the first delta before it starts the response. Every failure up to that point SHALL be a normal HTTP error, with the same status code, `detail` and headers `POST /api/v1/estimate` returns for it. That includes validation, invalid configuration, `UnsupportedModelError`, `ProviderNotConfiguredError` and `UnsupportedProviderError`, and an `LLMUpstreamError` or `IncompleteEstimationError` raised before any text, once the fallback list is exhausted. In particular, a retryable upstream failure SHALL be a 503 with `Retry-After`.

#### Scenario: Model not allowed

- **WHEN** the request's `model` is not a catalog model of its provider
- **THEN** the response is 422 with the `UnsupportedModelError` message in `detail`, not an event stream

#### Scenario: Provider down before any text

- **WHEN** the provider fails with a retryable error before the first delta and no fallback provider is configured
- **THEN** the response is 503 with a `Retry-After` header and the error's message in `detail`

#### Scenario: Fallback before any text

- **WHEN** `LLM_PROVIDERS=anthropic,openai` is set, Anthropic fails with a server error before the first delta and OpenAI streams the answer
- **THEN** the response is 200, the token events carry OpenAI's text, and `done` has `provider` `openai` and `fallback.requested_provider` `anthropic`

### Requirement: Errors during the stream

Once a token event has been sent, a failure SHALL be reported as one `error` event, after which the response ends. The event's fields SHALL be:

- for `LLMUpstreamError`: `status_code` 503 when `retryable`, else 502; the error's message as `detail`; its `retryable` and `reason`;
- for `IncompleteEstimationError`: `status_code` 502, `retryable` false, `reason` `incomplete`;
- for any other exception: `status_code` 500, `detail` `Internal server error`, `retryable` false, `reason` `internal`. The exception SHALL be logged with its traceback, and its message SHALL NOT be sent.

No `detail` SHALL contain an API key. A failed stream SHALL NOT be stored in the response cache.

#### Scenario: Provider fails partway

- **WHEN** the provider sends two deltas and then fails with a retryable error
- **THEN** the client receives two `token` events and one `error` event with `status_code` 503, `retryable` true and the error's `reason`, and no `done` event

#### Scenario: Truncated estimation

- **WHEN** the stream ends with `finish_reason` `length`
- **THEN** the last event is `error` with `status_code` 502 and `reason` `incomplete`

#### Scenario: Unexpected failure

- **WHEN** an unexpected exception is raised after the first token
- **THEN** the last event is `error` with `status_code` 500 and `detail` `Internal server error`, and the traceback is logged

### Requirement: Client disconnect closes the provider stream

When the client disconnects before the stream ends, the route SHALL close the estimation stream promptly, at the latest once the delta in progress has been received. As a result:

- the provider stream is closed;
- `estimation_cancelled` is logged with the request's `request_id`;
- nothing is stored in the response cache;
- the server holds no worker thread for the abandoned request.

#### Scenario: Client leaves mid-stream

- **WHEN** a client reads three token events from a running server and closes the connection
- **THEN** within a short time the provider stream is closed, `estimation_cancelled` is logged once, and no `cache_stored` event is logged

### Requirement: Stream logging

The stream route SHALL log the same service events as `POST /api/v1/estimate`: `estimation_generated`, cache events and `llm_fallback`. Each event SHALL carry the request's `request_id`.

A failure SHALL be logged once as `estimation_failed`, with `status_code`, `error_type` and `streamed` (`false` for an HTTP error before the stream, `true` for an `error` event).

`request_completed` SHALL be logged when the response ends, with the status code sent at the start (200 for a stream, even one that ended with an `error` event).

The transcription text SHALL NOT be logged.

#### Scenario: Error event logged

- **WHEN** a stream ends with an `error` event
- **THEN** one `estimation_failed` event is logged with `streamed` true and the event's `status_code`

#### Scenario: Request ID on stream events

- **WHEN** a client sends `X-Request-ID: abc-123` to the stream route
- **THEN** the response header and the `estimation_generated` event carry `abc-123`

### Requirement: Stream documented in OpenAPI

The route SHALL appear in the OpenAPI schema with a summary. It SHALL document:

- the `text/event-stream` success response, with the three event types;
- the same error responses as `POST /api/v1/estimate` (422, 500, 501, 502, 503).

#### Scenario: Route in Swagger

- **WHEN** a client requests `GET /openapi.json`
- **THEN** it contains `POST /api/v1/estimate/stream` with a `text/event-stream` 200 response and the error responses
