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
| `estimation_generated` | INFO | `provider`, `model`, `model_snapshot`, `provider_request_id`, `stop_reason`, `use_examples`, `streamed`, `transcription_chars`, `input_tokens`, `output_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `cost_usd`, `llm_duration_ms`, `first_token_ms` (null when not streamed) |
| `estimation_evaluated` | INFO | `is_estimation`, `score`, `failed` |
| `estimation_incomplete` | WARNING | the same fields as `estimation_generated`, plus `reason` (`truncated`, `refused` or `empty`) |
| `estimation_cancelled` | WARNING | `provider`, `model`, `model_snapshot`, `provider_request_id`, `use_examples`, `transcription_chars`, `output_chars` (text received before closing), `first_token_ms` (null if no text arrived), `llm_duration_ms` (until closing), `input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `output_tokens` (null for both providers: usage arrives only at the end of a stream), `cost_usd_known` (null: no token count is known before the end) |
| `llm_request_failed` | WARNING | `provider`, `model`, `error_type` (the service error class), `retryable`, `upstream_status` (when the provider returned one), `retry_after` (when given), `error`, `llm_duration_ms` |
| `estimation_failed` | WARNING | `status_code`, `error_type`, and `error` (the message) only for errors the service did not already log (an unsupported model or provider) |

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

### Requirement: One format for all loggers

Logs from the standard library's `logging`, including uvicorn's server logs and LiteLLM's logs, SHALL be rendered with the same processors and renderer as the application's own events. `LOG_LEVEL` SHALL set the level of the `app` loggers. Third-party loggers, LiteLLM's included, SHALL default to WARNING, so its debug and info output stays out of the application log.

#### Scenario: Third-party log in JSON

- **WHEN** `APP_ENV=production` and a standard-library logger outside `app` (for example `uvicorn.error`) logs a warning
- **THEN** the line is a JSON object with the same keys as the application's events

#### Scenario: Library debug output stays quiet

- **WHEN** `LOG_LEVEL=DEBUG`
- **THEN** `app` loggers emit DEBUG events, and the LiteLLM, `openai` and `httpx` loggers still filter below WARNING

#### Scenario: LiteLLM warning in the shared format

- **WHEN** LiteLLM logs a warning while a request is handled
- **THEN** it appears in the shared format, with the request's `request_id`
