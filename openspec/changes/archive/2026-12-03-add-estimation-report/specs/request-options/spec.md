# Spec

## ADDED Requirements

### Requirement: Provider override

With `provider` set (`anthropic` or `openai`), the service SHALL send the request to that provider instead of `LLM_PROVIDER`, using that provider's API key from the settings, and the response's `provider` SHALL be that provider. When `model` is not set, the model SHALL be the provider's default: `LLM_MODEL` when the provider is the configured one, otherwise the provider's default model from `app/model_catalog.py` (`DEFAULT_MODELS`). When the selected provider's API key is not configured, the service SHALL raise `ProviderNotConfiguredError`, without calling any LLM, with a message that names the provider, the missing variable and the providers that are available, and never any key value. A provider name other than `anthropic` or `openai` SHALL be rejected by the request schema.

#### Scenario: Other provider with its default model

- **WHEN** `LLM_PROVIDER=anthropic`, `OPENAI_API_KEY` is set, and the request has `provider` `openai` and no `model`
- **THEN** the request goes to OpenAI with `gpt-4o-mini`, and the response's `provider` is `openai` and its `model` `gpt-4o-mini`

#### Scenario: Configured provider keeps LLM_MODEL

- **WHEN** `LLM_PROVIDER=anthropic`, `LLM_MODEL=claude-haiku-5-5`, and the request has `provider` `anthropic` and no `model`
- **THEN** the request goes to `claude-haiku-5-5`

#### Scenario: Provider and model together

- **WHEN** `OPENAI_API_KEY` is set and the request has `provider` `openai` and `model` `gpt-6-luna`
- **THEN** the request goes to OpenAI with `gpt-6-luna` and `reasoning_effort` `low`

#### Scenario: Provider without a key

- **WHEN** `LLM_PROVIDER=anthropic`, `OPENAI_API_KEY` is not set, and the request has `provider` `openai`
- **THEN** the response is 422, the message names `OPENAI_API_KEY` and the available provider `anthropic`, and no LLM is called

#### Scenario: Unknown provider

- **WHEN** the request has `provider` `gemini`
- **THEN** the response is 422 from the request validation, and no LLM is called

## MODIFIED Requirements

### Requirement: Optional request parameters

`POST /api/v1/estimate` SHALL accept four optional fields besides `transcription`, documented in the OpenAPI schema with their defaults:

- `use_examples` (boolean, default `true`);
- `evaluate` (boolean, default `true`);
- `provider` (`anthropic`, `openai` or null, default `null`);
- `model` (string or null, default `null`).

A request that sends none of them SHALL behave exactly as before these options existed.

#### Scenario: Defaults keep the current behavior

- **WHEN** a request sends only `transcription`
- **THEN** the system prompt includes the examples, the configured `LLM_PROVIDER` and `LLM_MODEL` are used, and the response includes the evaluation

#### Scenario: Options visible in Swagger

- **WHEN** `/openapi.json` is read
- **THEN** `EstimationRequest` lists `use_examples`, `evaluate`, `provider` and `model` with their defaults and descriptions

### Requirement: Model override

With `model` set, the service SHALL use that model for the request instead of the provider's default model, with the model's request options and prices from the catalog, and the response's `model` SHALL be that model. The model SHALL be in `app/model_catalog.py` and belong to the request's provider (`provider` when set, otherwise `LLM_PROVIDER`); otherwise the service SHALL raise `UnsupportedModelError`, without calling any LLM, with a message that names the model, the provider and the allowed models.

#### Scenario: Allowed override

- **WHEN** `LLM_PROVIDER=anthropic` and the request has `model` `claude-haiku-5-5`
- **THEN** the request goes to `claude-haiku-5-5` with `output_config.effort` `low`, and the response's `model` is `claude-haiku-5-5`

#### Scenario: Model of the other provider

- **WHEN** `LLM_PROVIDER=anthropic`, the request has no `provider` and has `model` `gpt-6-luna`
- **THEN** the response is 422, the message lists the allowed Anthropic models, and no LLM is called

#### Scenario: Model that does not match the requested provider

- **WHEN** `OPENAI_API_KEY` is set and the request has `provider` `openai` and `model` `claude-haiku-4-5`
- **THEN** the response is 422, the message lists the allowed OpenAI models, and no LLM is called

#### Scenario: Unknown model

- **WHEN** the request has `model` `my-custom-model`, which is not in the catalog
- **THEN** the response is 422 and no LLM is called
