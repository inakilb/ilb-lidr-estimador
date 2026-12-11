# Spec

## MODIFIED Requirements

### Requirement: Structured log events

The application SHALL log through structlog. Every log line SHALL be one event with these fields:

- `timestamp`: ISO 8601, UTC;
- `level`;
- `logger`: the logger name;
- `event`: a short snake_case event name;
- the event's own fields;
- `request_id`, when the event happens while a request is being handled.

The application SHALL log at least these events:

| Event | Level | Fields |
| ----- | ----- | ------ |
| `app_started` | INFO | `version`, `environment`, `provider`, `model`, `log_level` |
| `app_stopped` | INFO | none |
| `invalid_configuration` | ERROR | `problems` (variable names and reasons, no values) |
| `estimation_generated` | INFO | `provider`, `model`, `model_snapshot`, `provider_request_id`, `stop_reason`, `use_examples`, `prompt_version`, `system_prompt_sha256` (first 16 hex characters), `example_count`, `project_type`, `detail_level`, `output_format`, `streamed`, `description_chars`, `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `cost_usd`, `llm_duration_ms`, `first_token_ms` (null when not streamed) |
| `estimation_evaluated` | INFO | `is_estimation`, `score`, `failed` |
| `prompt_rendered` | DEBUG | `version`, `template`, `sha256` (first 16 hex characters), `chars`, `example_count` (system templates); never the text (see `prompt-templates`) |
| `estimation_evaluation_skipped` | INFO | `output_format`, `detail_level` (the evaluation does not apply to them, see `estimation-evaluation`) |
| `estimation_incomplete` | WARNING | the same fields as `estimation_generated`, plus `reason` (`truncated`, `refused` or `empty`) |
| `estimation_cancelled` | WARNING | `provider`, `model`, `model_snapshot`, `provider_request_id`, `use_examples`, `prompt_version`, `system_prompt_sha256`, `example_count`, `project_type`, `detail_level`, `output_format`, `description_chars`, `output_chars` (text received before closing), `first_token_ms` (null if no text arrived), `llm_duration_ms` (until closing), `input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `output_tokens` (null for both providers: usage arrives only at the end of a stream), `cost_usd_known` (null: no token count is known before the end) |
| `llm_request_failed` | WARNING | `provider`, `model`, `error_type` (the service error class), `retryable`, `upstream_status` (when the provider returned one), `retry_after` (when given), `error`, `llm_duration_ms` |
| `estimation_failed` | WARNING (ERROR for an unexpected exception during a stream, with its traceback) | `status_code`, `error_type`, `streamed` (`false` for an HTTP error, `true` for an `error` event of `POST /api/v1/estimate/stream`), and `error` (the message) only for errors the service did not already log (an unsupported model or provider) |

A provider failure SHALL produce exactly one `llm_request_failed` event (in the service) and one `estimation_failed` event (in the router, for the HTTP mapping), not two descriptions of the same failure. `llm_duration_ms` SHALL measure only the provider call, with a monotonic clock.

#### Scenario: Estimation events have fields

- **WHEN** an estimation is generated
- **THEN** an `estimation_generated` event is logged with every field in the table as a separate field, and an `estimation_evaluated` event with `score` and `failed`

#### Scenario: Streamed estimation logged

- **WHEN** an estimation is streamed to the end
- **THEN** its `estimation_generated` event has `streamed` true and a numeric `first_token_ms`; a non-streamed one has `streamed` false and `first_token_ms` null

#### Scenario: Cost logged for an incomplete answer

- **WHEN** the provider's answer is truncated (`length`), refused, or empty
- **THEN** an `estimation_incomplete` event is logged with the token counts, `cost_usd` and `reason`, before the 502 is returned

#### Scenario: Provider failure logged once

- **WHEN** the provider returns 429 with `Retry-After: 30`
- **THEN** one `llm_request_failed` event is logged with `upstream_status` 429 and `retry_after` 30 when LiteLLM exposes the header, and one `estimation_failed` event with `status_code` 503

#### Scenario: Cancelled stream logged

- **WHEN** a streamed estimation is closed by its consumer before it ends
- **THEN** one `estimation_cancelled` event is logged with `output_chars`, `provider_request_id` and `llm_duration_ms`, and no `estimation_generated` event

#### Scenario: Cancelled stream has no estimated usage

- **WHEN** an Anthropic or OpenAI stream is closed before its usage chunk
- **THEN** `estimation_cancelled` has null token counts and a null `cost_usd_known`, and no estimated values

#### Scenario: Failure logged with its transport

- **WHEN** an estimation fails with an HTTP error, or with an `error` event after the first streamed token
- **THEN** one `estimation_failed` event is logged with `streamed` `false` or `true` respectively

#### Scenario: Description length, never its text

- **WHEN** an estimation is generated
- **THEN** its events carry `description_chars` and the prompt parameters, and no `transcription_chars` field or description text

#### Scenario: Estimation traceable to its prompt

- **WHEN** an estimation is generated
- **THEN** its `estimation_generated` event has `system_prompt_sha256` equal to the first 16 hex characters of the SHA-256 of the system prompt sent, and `example_count` equal to the number of examples it included, also when the prompt came from the service's cache
