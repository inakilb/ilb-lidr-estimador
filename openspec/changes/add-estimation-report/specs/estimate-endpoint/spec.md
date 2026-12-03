# Spec

## MODIFIED Requirements

### Requirement: Request schema

The request body SHALL be validated by `EstimationRequest`, with a required field `transcription`:

- surrounding whitespace is trimmed;
- after trimming, values shorter than 50 characters are rejected (as in the course's `session_2` branch), which also covers empty and whitespace-only values;
- values longer than 50,000 characters are rejected;
- unknown fields are ignored.

It SHALL also accept the optional fields `use_examples` (boolean, default `true`), `evaluate` (boolean, default `true`), `provider` (`anthropic`, `openai` or null, default `null`) and `model` (string or null, default `null`), defined in `request-options`, and SHALL pass them to the LLM service.

The schema SHALL include an example transcription for the API documentation, and SHALL declare the minimum and maximum lengths in the OpenAPI schema.

#### Scenario: Missing or empty transcription

- **WHEN** the body is `{}`, `{"transcription": ""}` or `{"transcription": "   "}`
- **THEN** the response is 422 and the LLM service is not called

#### Scenario: Transcription too short

- **WHEN** the transcription has fewer than 50 characters after trimming, even if surrounding whitespace makes the raw value longer
- **THEN** the response is 422 with a message stating the minimum length, and the LLM service is not called

#### Scenario: Minimum length accepted

- **WHEN** the transcription has exactly 50 characters after trimming
- **THEN** the request is accepted and the LLM service receives the trimmed text

#### Scenario: Transcription too long

- **WHEN** the transcription has more than 50,000 characters
- **THEN** the response is 422 and the LLM service is not called

#### Scenario: Whitespace trimmed

- **WHEN** the transcription has leading or trailing whitespace
- **THEN** the LLM service receives it trimmed

#### Scenario: Options passed to the service

- **WHEN** the request sets `use_examples`, `evaluate`, `provider` or `model`
- **THEN** the LLM service receives those values; when omitted, it receives `true`, `true`, `null` and `null`

### Requirement: Error mapping

Service failures SHALL be returned as JSON errors with a `detail` message and these status codes:

- `UnsupportedModelError` → 422;
- `ProviderNotConfiguredError` → 422;
- `UnsupportedProviderError` → 501;
- `LLMUpstreamError` with `retryable` true → 503, with a `Retry-After` header;
- `LLMUpstreamError` with `retryable` false → 502;
- `IncompleteEstimationError` → 502;
- invalid configuration when loading the settings → 500.

No `detail` message SHALL contain an API key.

#### Scenario: Model not allowed

- **WHEN** the service raises `UnsupportedModelError` for the request's `model`
- **THEN** the response is 422 with the error's message in `detail`

#### Scenario: Provider not configured

- **WHEN** the service raises `ProviderNotConfiguredError` for the request's `provider`
- **THEN** the response is 422 with the error's message in `detail`, which names the missing variable and no key value

#### Scenario: Provider temporarily unavailable

- **WHEN** the service raises `LLMUpstreamError` with `retryable` true
- **THEN** the response is 503 with a `Retry-After` header and the error's message in `detail`

#### Scenario: Provider failure that will not fix itself

- **WHEN** the service raises `LLMUpstreamError` with `retryable` false (for example, no credits or an invalid key)
- **THEN** the response is 502 with the error's message in `detail`

#### Scenario: Incomplete estimation

- **WHEN** the service raises `IncompleteEstimationError`
- **THEN** the response is 502

#### Scenario: Unsupported provider

- **WHEN** the service raises `UnsupportedProviderError`
- **THEN** the response is 501

#### Scenario: Invalid configuration

- **WHEN** loading the settings fails (for example, the selected provider's API key is missing)
- **THEN** the response is 500 with a `detail` that names the configuration problem without exposing any secret value
