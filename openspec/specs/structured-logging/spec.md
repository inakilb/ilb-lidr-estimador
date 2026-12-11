# Spec

## Purpose

Defines the application's structured logging with structlog: one event with named fields per line (JSON in production, console otherwise) shared by the app, uvicorn and LiteLLM; the events the service logs (including costs of incomplete answers and provider failures); the request ID that ties a request's events together; logging of unexpected errors; and the rule that API keys and transcriptions are never logged.

## Requirements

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

### Requirement: Renderer by environment

With `APP_ENV=production`, each log line SHALL be a single JSON object. With any other `APP_ENV`, log lines SHALL be rendered in structlog's human-readable console format.

#### Scenario: JSON in production

- **WHEN** the application runs with `APP_ENV=production` and logs an event
- **THEN** the line parses as JSON, with `timestamp`, `level`, `logger` and `event` keys

#### Scenario: Console in development

- **WHEN** the application runs with `APP_ENV=development`
- **THEN** log lines are human-readable, not JSON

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

### Requirement: Request ID

Each HTTP request SHALL get a request ID. The ID is the incoming `X-Request-ID` header when it is 1–64 characters of letters, digits, `-`, `_` and `.`; otherwise a new UUID4. The ID SHALL be:

- bound to every log event emitted while handling the request;
- returned in the `X-Request-ID` response header, for errors too;
- recorded in one `request_completed` event per request, with `method`, `path`, `status_code` and `duration_ms`.

uvicorn's own access log SHALL be disabled, so each request is logged once.

#### Scenario: Generated request ID

- **WHEN** a request arrives without `X-Request-ID`
- **THEN** the response has an `X-Request-ID` header with a UUID, and the request's log events carry the same `request_id`

#### Scenario: Propagated request ID

- **WHEN** a request arrives with `X-Request-ID: abc-123`
- **THEN** the response header and the log events use `abc-123`

#### Scenario: Unsafe request ID replaced

- **WHEN** a request arrives with an `X-Request-ID` containing spaces, newlines or more than 64 characters
- **THEN** a new UUID is used instead

### Requirement: Unexpected errors logged

An exception that no handler maps to an HTTP error SHALL be logged once as an `unhandled_exception` event at ERROR level, with the exception type, the traceback, `method`, `path` and `request_id`. The client SHALL receive a 500 with a generic `detail` (no exception text) and the `X-Request-ID` header, and the request SHALL still produce its `request_completed` event with `status_code` 500.

#### Scenario: Bug in the service

- **WHEN** the service raises an unexpected `RuntimeError` while handling `POST /api/v1/estimate`
- **THEN** the response is 500 with `X-Request-ID`, an `unhandled_exception` event with the traceback and that `request_id` is logged, and a `request_completed` event with `status_code` 500 follows

### Requirement: No secrets or transcriptions in logs

Log events SHALL NOT contain API key values or the transcription text. They MAY contain lengths, counts, model names, token usage, costs and evaluation results.

#### Scenario: Key and transcription absent

- **WHEN** an estimation is requested with a fake API key and a distinctive transcription, and all log output is captured
- **THEN** neither the key nor the transcription text appears in it

### Requirement: Response cache events

The service SHALL log the response cache with these events, each with `key_prefix` (the first 16 hex characters of the digest, never the full key or the transcription):

- `cache_hit` (INFO): `provider`, `model`, `cached_at`, `saved_cost_usd`, `streamed`;
- `cache_miss` (DEBUG);
- `cache_stored` (DEBUG): `ttl_seconds`, `bypass` (whether the entry replaced one through `use_cache` false);
- `cache_unavailable` (WARNING): `operation` (`get`, `set` or `ping`) and `error_type` (an authentication failure is `AuthenticationError`), never the URL, the user or the password.

`estimation_generated` SHALL gain `response_cache`, the result's cache status (`miss`, `bypass`, `disabled` or `unavailable`). A hit makes no provider call, so it logs `cache_hit` and no `estimation_generated`. Together with the existing token fields, this keeps a response cache hit, a prompt cache hit (`cache_read_input_tokens` > 0) and a full-price call distinguishable in the logs.

#### Scenario: Hit logged

- **WHEN** a request is served from the cache
- **THEN** `cache_hit` is logged with the provider, model and saved cost, and no `estimation_generated` is logged

#### Scenario: Miss logged with its status

- **WHEN** a request misses and the LLM is called
- **THEN** `estimation_generated` has `response_cache` `miss` and `cache_stored` follows

#### Scenario: Nothing secret

- **WHEN** any cache event is logged
- **THEN** it contains neither the transcription, nor the full key, nor `REDIS_URL`, `REDIS_USERNAME` or `REDIS_PASSWORD`

### Requirement: Fallback events

Each time the service moves to the next provider, it SHALL log one `llm_fallback` event (WARNING) with:

- `from_provider` and `from_model`: the target that failed;
- `to_provider` and `to_model`: the next provider of the fallback list;
- `reason`: the failure's reason code;
- `upstream_status`;
- `streamed`.

Each failed call SHALL still log its own `llm_request_failed`, before the `llm_fallback` that follows it. `estimation_generated` SHALL gain `fallback_from`: `<provider>/<model>` of the requested target when the fallback answered, null otherwise. A fallback served from the response cache logs `cache_hit` as usual, after `llm_fallback`. No event SHALL contain an API key or the transcription.

#### Scenario: Fallback logged

- **WHEN** a request for Anthropic fails with a 529 and OpenAI answers
- **THEN** the log has, in order:
  - `llm_request_failed` for Anthropic;
  - `llm_fallback` with `from_provider` `anthropic`, `to_provider` `openai` and `reason` `server_error`;
  - `estimation_generated` for OpenAI with `fallback_from` `anthropic/claude-haiku-4-5`

#### Scenario: No fallback, no field value

- **WHEN** the requested provider answers
- **THEN** `estimation_generated` has `fallback_from` null and no `llm_fallback` is logged
