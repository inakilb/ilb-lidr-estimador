# Spec

## ADDED Requirements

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

## MODIFIED Requirements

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
