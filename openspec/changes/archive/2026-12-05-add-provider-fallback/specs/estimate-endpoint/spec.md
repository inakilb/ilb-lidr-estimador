# Spec

## MODIFIED Requirements

### Requirement: Response schema

A successful response SHALL match `EstimationResponse`:

- `estimation` (string): the Markdown estimation;
- `model` (string): the model used;
- `provider` (string);
- `usage` (object): `input_tokens`, `output_tokens`, `cache_read_input_tokens` and `cache_creation_input_tokens` (integers); all 0 on a response cache hit;
- `estimated_cost_usd` (number or null); 0 on a response cache hit;
- `generated_at` (an ISO 8601 UTC timestamp);
- `use_examples` (boolean): whether the system prompt included the examples;
- `validation` (object or null): the automatic evaluation of the estimation, with `is_estimation` (boolean), `score` (number from 0 to 1, or null when the text is not an estimation), `checks` (an object mapping each check name to `true`, `false` or `null` for not applicable) and `issues` (a list of strings); `null` when the request sets `evaluate` false;
- `cache` (object): `status` (`hit`, `miss`, `bypass`, `disabled` or `unavailable`) and, only on a hit, `cached_at` (ISO 8601 UTC), `saved_usage` (the four token counts of the original call) and `saved_cost_usd` (number or null);
- `fallback` (object or null): when a fallback provider answered, `requested_provider`, `requested_model`, `reason` (the requested target's failure: `rate_limited`, `server_error`, `timeout`, `connection`, `quota_exhausted` or `auth_error`) and `attempts` (every failed attempt in order, each with `provider`, `model` and `reason`); `null` otherwise. `provider` and `model` are then the ones that answered.

#### Scenario: Course fields plus extras

- **WHEN** the LLM service returns a result
- **THEN** the response body contains `estimation`, `model` and `provider` with the result's values, the four token counts under `usage`, `estimated_cost_usd`, a UTC `generated_at`, `use_examples`, `validation` with the result's evaluation, and `cache` with the result's cache status

#### Scenario: Validation of a non-estimation answer

- **WHEN** the model answers with a sentence saying the text cannot be estimated
- **THEN** the response is 200 with `validation.is_estimation` false, `validation.score` null and empty `checks`

#### Scenario: Cached response

- **WHEN** the same request is sent twice with the cache available
- **THEN** the second response has `cache.status` `hit`, `usage` all 0, `estimated_cost_usd` 0, and `cache.saved_usage` and `cache.saved_cost_usd` equal to the first response's `usage` and `estimated_cost_usd`

#### Scenario: Fallback in the response

- **WHEN** the requested provider fails with a 529 and the fallback answers
- **THEN** the response is 200 with the fallback's `provider` and `model`, and `fallback` with the requested provider and model, `reason` `server_error` and one entry in `attempts`; without a fallback, `fallback` is `null`
