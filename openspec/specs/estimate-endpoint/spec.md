# Spec

## Purpose

Defines the HTTP contract for estimations: the `POST /estimate` route (served at `/api/v1/estimate`), request validation, the response with the course fields plus usage, cost and timestamp, the mapping of service errors to HTTP status codes, and how settings are injected. The route stays thin: it delegates all business logic to the LLM service.

## Requirements

### Requirement: Estimation route

`app/routers/estimations.py` SHALL expose an `APIRouter` named `router` with a `POST /estimate` operation. When the router is included with the prefix `/api/v1`, the operation SHALL be served at `POST /api/v1/estimate`. The operation SHALL call the LLM service with the request's description, its prompt parameters and the injected settings, and return the result as JSON with status 200.

#### Scenario: Successful estimation

- **WHEN** a client sends `POST /api/v1/estimate` with `{"description": "<meeting text>", "project_type": "website", "detail_level": "detailed", "output_format": "phases_table"}`
- **THEN** the response is 200 with a JSON body containing the generated `estimation`, `model` and `provider`

### Requirement: Request schema

The request body SHALL be validated by `EstimationRequest`, with a required field `description` (the project description, usually a meeting transcription; named `transcription` before session 4):

- surrounding whitespace is trimmed;
- after trimming, values shorter than 50 characters are rejected (as in the course's `session_2` branch), which also covers empty and whitespace-only values;
- values longer than 50,000 characters are rejected;
- unknown fields are ignored.

It SHALL require the three prompt parameters `project_type` (`mobile_app`, `web_saas`, `internal_tool`, `data_pipeline`, `website` or `ecommerce`), `detail_level` (`summary`, `medium` or `detailed`) and `output_format` (`phases_table`, `line_items` or `narrative`), defined in `request-options`; a missing or unknown value SHALL be rejected with 422. It SHALL also accept the optional fields `use_examples` (boolean, default `true`), `evaluate` (boolean, default `true`), `use_cache` (boolean, default `true`), `provider` (`anthropic`, `openai`, `gemini` or null, default `null`) and `model` (string or null, default `null`), defined in `request-options`, and SHALL pass the parameters and the options to the LLM service.

The schema SHALL include an example description for the API documentation, and SHALL declare the minimum and maximum lengths in the OpenAPI schema.

#### Scenario: Missing or empty description

- **WHEN** the body has no `description`, or `"description": ""` or `"   "`, even with valid parameters
- **THEN** the response is 422 and the LLM service is not called

#### Scenario: Description too short

- **WHEN** the description has fewer than 50 characters after trimming, even if surrounding whitespace makes the raw value longer
- **THEN** the response is 422 with a message stating the minimum length, and the LLM service is not called

#### Scenario: Minimum length accepted

- **WHEN** the description has exactly 50 characters after trimming
- **THEN** the request is accepted and the LLM service receives the trimmed text

#### Scenario: Description too long

- **WHEN** the description has more than 50,000 characters
- **THEN** the response is 422 and the LLM service is not called

#### Scenario: Whitespace trimmed

- **WHEN** the description has leading or trailing whitespace
- **THEN** the LLM service receives it trimmed

#### Scenario: Options passed to the service

- **WHEN** the request sets `use_examples`, `evaluate`, `use_cache`, `provider` or `model`
- **THEN** the LLM service receives those values; when omitted, it receives `true`, `true`, `true`, `null` and `null`

#### Scenario: Prompt parameters required

- **WHEN** the body has a valid `description` but omits `project_type`, `detail_level` or `output_format`, or sends a value outside its list
- **THEN** the response is 422 naming the field (and, for an unknown value, the allowed values), and the LLM service is not called

#### Scenario: Old field name rejected

- **WHEN** the body sends `transcription` instead of `description`
- **THEN** the response is 422 for the missing `description`

#### Scenario: Parameters passed to the service

- **WHEN** a valid request sets `project_type` `ecommerce`, `detail_level` `summary` and `output_format` `narrative`
- **THEN** the LLM service receives those three values

### Requirement: Response schema

A successful response SHALL match `EstimationResponse`:

- `estimation` (string): the Markdown estimation;
- `model` (string): the model used;
- `provider` (string);
- `usage` (object): `input_tokens`, `output_tokens`, `cache_read_input_tokens` and `cache_creation_input_tokens` (integers); all 0 on a response cache hit;
- `estimated_cost_usd` (number or null); 0 on a response cache hit;
- `generated_at` (an ISO 8601 UTC timestamp);
- `use_examples` (boolean): whether the system prompt included the examples;
- `prompt_version` (string): the prompt version used (`v2` by default);
- `project_type`, `detail_level` and `output_format`: the request's prompt parameters;
- `llm_duration_ms` (number or null): how long the LLM call took, in milliseconds, measured by the service; null on a response cache hit;
- `first_token_ms` (number or null): for a streamed estimation (`POST /api/v1/estimate/stream`), the time to the first text delta, in milliseconds; null for `POST /api/v1/estimate`;
- `validation` (object or null): the automatic evaluation of the estimation, with `is_estimation` (boolean), `score` (number from 0 to 1, or null when the text is not an estimation), `checks` (an object mapping each check name to `true`, `false` or `null` for not applicable) and `issues` (a list of strings); `null` when the request sets `evaluate` false or the evaluation does not apply to the requested format (see `estimation-evaluation`);
- `cache` (object): `status` (`hit`, `miss`, `bypass`, `disabled` or `unavailable`) and, only on a hit, `cached_at` (ISO 8601 UTC), `saved_usage` (the four token counts of the original call) and `saved_cost_usd` (number or null);
- `fallback` (object or null): when a fallback provider answered, `requested_provider`, `requested_model`, `reason` (the requested target's failure: `rate_limited`, `server_error`, `timeout`, `connection`, `quota_exhausted` or `auth_error`) and `attempts` (every failed attempt in order, each with `provider`, `model` and `reason`); `null` otherwise. `provider` and `model` are then the ones that answered.

#### Scenario: Course fields plus extras

- **WHEN** the LLM service returns a result
- **THEN** the response body contains `estimation`, `model` and `provider` with the result's values, the four token counts under `usage`, `estimated_cost_usd`, a UTC `generated_at`, `use_examples`, `prompt_version`, the three prompt parameters, `validation` with the result's evaluation, and `cache` with the result's cache status

#### Scenario: Validation of a non-estimation answer

- **WHEN** the model answers with a sentence saying the text cannot be estimated
- **THEN** the response is 200 with `validation.is_estimation` false, `validation.score` null and empty `checks`

#### Scenario: Cached response

- **WHEN** the same request is sent twice with the cache available
- **THEN** the second response has `cache.status` `hit`, `usage` all 0, `estimated_cost_usd` 0, and `cache.saved_usage` and `cache.saved_cost_usd` equal to the first response's `usage` and `estimated_cost_usd`

#### Scenario: Fallback in the response

- **WHEN** the requested provider fails with a 529 and the fallback answers
- **THEN** the response is 200 with the fallback's `provider` and `model`, and `fallback` with the requested provider and model, `reason` `server_error` and one entry in `attempts`; without a fallback, `fallback` is `null`

#### Scenario: Timings in the response

- **WHEN** an estimation is generated by `POST /api/v1/estimate`
- **THEN** the response has `llm_duration_ms` as a number and `first_token_ms` null; on a response cache hit, `llm_duration_ms` is null too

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

### Requirement: Injected settings

The operation SHALL obtain the settings through a FastAPI dependency based on `get_settings()`, so that tests can replace them with `app.dependency_overrides`.

#### Scenario: Settings overridden in tests

- **WHEN** a test overrides the settings dependency with custom settings
- **THEN** the LLM service is called with those settings
