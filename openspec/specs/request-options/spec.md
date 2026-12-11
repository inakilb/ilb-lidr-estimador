# Spec

## Purpose

Defines the optional per-request parameters of `POST /api/v1/estimate` (from the course's `session_2_live`): `use_examples` (prompt without the CAG examples), `evaluate` (skip the automatic evaluation), `provider` (override `LLM_PROVIDER` with another provider whose API key is configured), `model` (override within the request's provider, catalog models only) and `use_cache` (bypass the response cache and overwrite its entry), with defaults that keep the original behavior; and, since session 4, the three required prompt parameters (`project_type`, `detail_level`, `output_format`).

## Requirements

### Requirement: Optional request parameters

`POST /api/v1/estimate` SHALL accept five optional fields besides `description` and the three prompt parameters (see "Prompt parameters"), documented in the OpenAPI schema with their defaults:

- `use_examples` (boolean, default `true`);
- `evaluate` (boolean, default `true`);
- `provider` (`anthropic`, `openai`, `gemini` or null, default `null`);
- `model` (string or null, default `null`);
- `use_cache` (boolean, default `true`): read the response cache; with `false`, always call the LLM and overwrite the cached entry (`response-cache`).

A request that sends none of them SHALL behave exactly as before these options existed, apart from using the response cache when one is configured.

#### Scenario: Defaults keep the current behavior

- **WHEN** a request sends only `description` and the three prompt parameters, and no cache is configured
- **THEN** the system prompt includes the examples, the configured `LLM_PROVIDER` and `LLM_MODEL` are used, and the response includes the evaluation when the requested format allows it (see `estimation-evaluation`)

#### Scenario: Options visible in Swagger

- **WHEN** `/openapi.json` is read
- **THEN** `EstimationRequest` lists `use_examples`, `evaluate`, `provider`, `model` and `use_cache` with their defaults and descriptions

### Requirement: Estimate without examples

With `use_examples` false, the service SHALL send a system prompt that keeps the role, the estimation rules, the Spanish output format, the missing-information policy and the transcription-as-data rule, but contains none of the prompt version's examples (`load_examples()`) and no reference to examples. The response SHALL report `use_examples` false.

#### Scenario: Prompt without examples

- **WHEN** an estimation is requested with `use_examples` false
- **THEN** the system prompt sent to the provider contains no `meeting_summary` or `estimation` returned by `load_examples()`, but still contains the rules and the Spanish headings

#### Scenario: Response reports the option

- **WHEN** the request has `use_examples` false
- **THEN** the response has `use_examples` false

### Requirement: Skip the evaluation

With `evaluate` false, the service SHALL NOT evaluate the estimation, and the response's `validation` SHALL be `null`.

#### Scenario: Evaluation skipped

- **WHEN** an estimation is requested with `evaluate` false
- **THEN** `evaluate_estimation` is not called and the response has `validation` null

### Requirement: Model override

With `model` set, the service SHALL use that model for the request instead of the provider's default model, with the model's request options and prices from the catalog, and the response's `model` SHALL be that model. The model SHALL be one of the models the request's provider offers (`provider` when set, otherwise `LLM_PROVIDER`): its model list from the settings (`app-config`, "Model lists per provider"), or all of its catalog models when the list is empty. Otherwise the service SHALL raise `UnsupportedModelError`, without calling any LLM, with a message that names the model, the provider and the allowed models.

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

#### Scenario: Catalog model left out of the list

- **WHEN** `ANTHROPIC_MODELS=claude-haiku-4-5,claude-sonnet-5-5` and the request has `model` `claude-opus-5-5`
- **THEN** the response is 422, the message lists `claude-haiku-4-5` and `claude-sonnet-5-5`, and no LLM is called

### Requirement: Provider override

With `provider` set (`anthropic`, `openai` or `gemini`), the service SHALL send the request to that provider instead of `LLM_PROVIDER`, using that provider's API key from the settings, and the response's `provider` SHALL be that provider.

**Default model.** When `model` is not set, the model SHALL be the provider's default:

- `LLM_MODEL` when the provider is the configured one;
- otherwise the first entry of the provider's model list;
- or, when that list is empty, the provider's default model from `app/model_catalog.py` (`DEFAULT_MODELS`).

**Missing key.** When the selected provider's API key is not configured, the service SHALL raise `ProviderNotConfiguredError`, without calling any LLM. Its message names the provider, the missing variable and the providers that are available, and never any key value.

**Unknown provider.** A provider name other than `anthropic`, `openai` or `gemini` SHALL be rejected by the request schema.

#### Scenario: Other provider with its default model

- **WHEN** `LLM_PROVIDER=anthropic`, `OPENAI_API_KEY` is set, and the request has `provider` `openai` and no `model`
- **THEN** the request goes to OpenAI with `gpt-4o-mini`, and the response's `provider` is `openai` and its `model` `gpt-4o-mini`

#### Scenario: Other provider's list sets its default

- **WHEN** `LLM_PROVIDER=anthropic`, `GEMINI_API_KEY` is set, `GEMINI_MODELS=gemini-4-hydrogen,gemini-3.5-flash-lite`, and the request has `provider` `gemini` and no `model`
- **THEN** the request goes to Gemini with `gemini-4-hydrogen`

#### Scenario: Configured provider keeps LLM_MODEL

- **WHEN** `LLM_PROVIDER=anthropic`, `LLM_MODEL=claude-haiku-5-5`, and the request has `provider` `anthropic` and no `model`
- **THEN** the request goes to `claude-haiku-5-5`

#### Scenario: Provider and model together

- **WHEN** `OPENAI_API_KEY` is set and the request has `provider` `openai` and `model` `gpt-6-luna`
- **THEN** the request goes to OpenAI with `gpt-6-luna` and `reasoning_effort` `low`

#### Scenario: Provider without a key

- **WHEN** `LLM_PROVIDER=anthropic`, `GEMINI_API_KEY` is not set, and the request has `provider` `gemini`
- **THEN** the response is 422, the message names `GEMINI_API_KEY` and the available provider `anthropic`, and no LLM is called

#### Scenario: Unknown provider

- **WHEN** the request has `provider` `mistral`
- **THEN** the response is 422 from the request validation, and no LLM is called

### Requirement: Prompt parameters

`EstimationRequest` SHALL require three prompt parameters, defined as `str` enums in `app/schemas/parameters.py`, a module with no dependencies beyond the standard library:

- `project_type` (`ProjectType`): `mobile_app`, `web_saas`, `internal_tool` and `data_pipeline` (the session 4 brief's values), plus `website` and `ecommerce`;
- `detail_level` (`DetailLevel`): `summary`, `medium`, `detailed`;
- `output_format` (`OutputFormat`): `phases_table`, `line_items`, `narrative`.

The same module SHALL define the frozen data class `PromptParameters(project_type, detail_level, output_format)` and `DEFAULT_PROMPT_PARAMETERS` (`web_saas`, `detailed`, `phases_table`). The default SHALL NOT apply to API requests; it is used only where no request exists: `GET /api/v1/context` without query parameters, the defaults `GET /api/v1/config` suggests, and the LLM service's keyword default for internal callers. The parameters SHALL reach the prompt (see `prompt-templates`) and SHALL be echoed in the response.

#### Scenario: Values exposed in Swagger

- **WHEN** `/openapi.json` is read
- **THEN** `EstimationRequest` lists `project_type`, `detail_level` and `output_format` as required, each with its enum values

#### Scenario: Parameters change the prompt

- **WHEN** two requests with the same description differ only in `output_format`
- **THEN** the system prompts sent to the provider differ in their output format instructions

#### Scenario: Module without dependencies

- **WHEN** `app/schemas/parameters.py` is read
- **THEN** it imports only from the standard library

### Requirement: Prompt version per request

`POST /api/v1/estimate` and `POST /api/v1/estimate/stream` SHALL accept an optional query parameter `prompt_version`, documented in the OpenAPI schema: any existing prompt version (`v1`, `v2`, `v3` today), default `DEFAULT_PROMPT_VERSION` (`v3`). An invalid name or a version without a folder SHALL be rejected with 422 naming it, before any LLM call. The request body SHALL NOT change. The service SHALL render that version's prompt, and the response SHALL report it in `prompt_version`. With `v1`, which predates the prompt parameters, the parameters SHALL still be required and echoed, but they do not change the prompt.

#### Scenario: Version chosen

- **WHEN** a request is sent to `POST /api/v1/estimate?prompt_version=v2`
- **THEN** the LLM receives the `v2` system prompt for the request's parameters, and the response has `prompt_version` `v2`

#### Scenario: Default version

- **WHEN** a request is sent without `prompt_version`
- **THEN** the `v3` system prompt is used and the response has `prompt_version` `v3`

#### Scenario: Unknown version

- **WHEN** a request is sent with `prompt_version=v9` or `prompt_version=../v1`
- **THEN** the response is 422 naming the version and no LLM call is made

#### Scenario: Version on the stream route

- **WHEN** a stream is requested with `prompt_version=v1`
- **THEN** the LLM receives the `v1` system prompt and the `done` event has `prompt_version` `v1`
