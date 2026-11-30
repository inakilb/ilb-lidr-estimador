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
| `estimation_cancelled` | WARNING | `provider`, `model`, `model_snapshot`, `provider_request_id`, `use_examples`, `transcription_chars`, `output_chars` (text received before closing), `first_token_ms` (null if no text arrived), `llm_duration_ms` (until closing), `input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens` (known for Anthropic from the start of the stream, null for OpenAI), `output_tokens` (always null: not reported before the end), `cost_usd_known` (cost of the known tokens only, a lower bound of the billed cost; null when no token count is known) |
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

- **WHEN** the provider's answer is truncated (`max_tokens` or `length`), refused, or empty
- **THEN** an `estimation_incomplete` event is logged with the token counts, `cost_usd` and `reason`, before the 502 is returned

#### Scenario: Provider failure logged once

- **WHEN** the provider returns 429 with `Retry-After: 30`
- **THEN** one `llm_request_failed` event is logged with `upstream_status` 429 and `retry_after` 30, and one `estimation_failed` event with `status_code` 503

#### Scenario: Cancelled stream logged

- **WHEN** a streamed estimation is closed by its consumer before it ends
- **THEN** one `estimation_cancelled` event is logged with `output_chars`, `provider_request_id` and `llm_duration_ms`, and no `estimation_generated` event

#### Scenario: Known usage of a cancelled Anthropic stream

- **WHEN** an Anthropic stream that reported 300 input tokens and 6,400 cache-read tokens at its start is closed before it ends
- **THEN** `estimation_cancelled` has those token counts, `output_tokens` null, and `cost_usd_known` equal to the cost of the input-side tokens alone

#### Scenario: Cancelled OpenAI stream

- **WHEN** an OpenAI stream is closed before its usage chunk
- **THEN** `estimation_cancelled` has null token counts and a null `cost_usd_known`, and no estimated values
