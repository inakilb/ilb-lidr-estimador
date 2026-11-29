# Spec

## Purpose

Defines the optional per-request parameters of `POST /api/v1/estimate` (from the course's `session_2_live`): `use_examples` (prompt without the CAG examples), `evaluate` (skip the automatic evaluation) and `model` (override within the configured provider, catalog models only), with defaults that keep the original behavior.

## Requirements

### Requirement: Optional request parameters

`POST /api/v1/estimate` SHALL accept three optional fields besides `transcription`, documented in the OpenAPI schema with their defaults:

- `use_examples` (boolean, default `true`);
- `evaluate` (boolean, default `true`);
- `model` (string or null, default `null`).

A request that sends none of them SHALL behave exactly as before these options existed.

#### Scenario: Defaults keep the current behavior

- **WHEN** a request sends only `transcription`
- **THEN** the system prompt includes the examples, the configured `LLM_MODEL` is used, and the response includes the evaluation

#### Scenario: Options visible in Swagger

- **WHEN** `/openapi.json` is read
- **THEN** `EstimationRequest` lists `use_examples`, `evaluate` and `model` with their defaults and descriptions

### Requirement: Estimate without examples

With `use_examples` false, the service SHALL send a system prompt that keeps the role, the estimation rules, the Spanish output format, the missing-information policy and the transcription-as-data rule, but contains none of the `ESTIMATION_EXAMPLES` and no reference to examples. The response SHALL report `use_examples` false.

#### Scenario: Prompt without examples

- **WHEN** an estimation is requested with `use_examples` false
- **THEN** the system prompt sent to the provider contains no `meeting_summary` or `estimation` from `ESTIMATION_EXAMPLES`, but still contains the rules and the Spanish headings

#### Scenario: Response reports the option

- **WHEN** the request has `use_examples` false
- **THEN** the response has `use_examples` false

### Requirement: Skip the evaluation

With `evaluate` false, the service SHALL NOT evaluate the estimation, and the response's `validation` SHALL be `null`.

#### Scenario: Evaluation skipped

- **WHEN** an estimation is requested with `evaluate` false
- **THEN** `evaluate_estimation` is not called and the response has `validation` null

### Requirement: Model override

With `model` set, the service SHALL use that model for the request instead of `LLM_MODEL`, with the model's request options and prices from the catalog, and the response's `model` SHALL be that model. The model SHALL be in `app/model_catalog.py` and belong to the configured provider; otherwise the service SHALL raise `UnsupportedModelError`, without calling any LLM, with a message that names the model, the configured provider and the allowed models.

#### Scenario: Allowed override

- **WHEN** `LLM_PROVIDER=anthropic` and the request has `model` `claude-haiku-5-5`
- **THEN** the request goes to `claude-haiku-5-5` with `output_config.effort` `low`, and the response's `model` is `claude-haiku-5-5`

#### Scenario: Model of the other provider

- **WHEN** `LLM_PROVIDER=anthropic` and the request has `model` `gpt-6-luna`
- **THEN** the response is 422, the message lists the allowed Anthropic models, and no LLM is called

#### Scenario: Unknown model

- **WHEN** the request has `model` `my-custom-model`, which is not in the catalog
- **THEN** the response is 422 and no LLM is called
