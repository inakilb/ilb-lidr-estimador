# Spec

## MODIFIED Requirements

### Requirement: Response schema

A successful response SHALL match `EstimationResponse`:

- `estimation` (string): the Markdown estimation;
- `model` (string);
- `provider` (string);
- `usage` (object): `input_tokens`, `output_tokens`, `cache_read_input_tokens` and `cache_creation_input_tokens` (integers);
- `estimated_cost_usd` (number or null);
- `generated_at` (an ISO 8601 UTC timestamp);
- `validation` (object): the automatic evaluation of the estimation, with `is_estimation` (boolean), `score` (number from 0 to 1, or null when the text is not an estimation), `checks` (an object mapping each check name to `true`, `false` or `null` for not applicable) and `issues` (a list of strings).

#### Scenario: Course fields plus extras

- **WHEN** the LLM service returns a result
- **THEN** the response body contains `estimation`, `model` and `provider` with the result's values, the four token counts under `usage`, `estimated_cost_usd`, a UTC `generated_at`, and `validation` with the result's evaluation

#### Scenario: Validation of a non-estimation answer

- **WHEN** the model answers with a sentence saying the text cannot be estimated
- **THEN** the response is 200 with `validation.is_estimation` false, `validation.score` null and empty `checks`
