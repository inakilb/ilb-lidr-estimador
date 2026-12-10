# Spec

## MODIFIED Requirements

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
