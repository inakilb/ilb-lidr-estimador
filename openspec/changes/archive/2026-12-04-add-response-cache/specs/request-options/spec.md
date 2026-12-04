# Spec

## MODIFIED Requirements

### Requirement: Optional request parameters

`POST /api/v1/estimate` SHALL accept five optional fields besides `transcription`, documented in the OpenAPI schema with their defaults:

- `use_examples` (boolean, default `true`);
- `evaluate` (boolean, default `true`);
- `provider` (`anthropic`, `openai` or null, default `null`);
- `model` (string or null, default `null`);
- `use_cache` (boolean, default `true`): read the response cache; with `false`, always call the LLM and overwrite the cached entry (`response-cache`).

A request that sends none of them SHALL behave exactly as before these options existed, apart from using the response cache when one is configured.

#### Scenario: Defaults keep the current behavior

- **WHEN** a request sends only `transcription` and no cache is configured
- **THEN** the system prompt includes the examples, the configured `LLM_PROVIDER` and `LLM_MODEL` are used, and the response includes the evaluation

#### Scenario: Options visible in Swagger

- **WHEN** `/openapi.json` is read
- **THEN** `EstimationRequest` lists `use_examples`, `evaluate`, `provider`, `model` and `use_cache` with their defaults and descriptions
