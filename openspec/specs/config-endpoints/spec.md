# Spec

## Purpose

Defines the read-only routes for frontends in `app/routers/config.py`: `GET /api/v1/config` (providers with an API key, their models, default model and fallback list, and whether a response cache is configured) and `GET /api/v1/context` (both system prompts and the CAG examples), with no LLM or Redis call and no secrets.

## Requirements

### Requirement: Config router

`app/routers/config.py` SHALL define a router, tagged `config`, with two read-only routes: `GET /config` and `GET /context`. The routes SHALL get the settings from the same settings dependency as the estimations router, so an invalid configuration is a 500 with a safe `detail`. Neither route SHALL call the LLM or the response cache.

#### Scenario: Invalid configuration

- **WHEN** the configuration is invalid and a client requests `GET /api/v1/config`
- **THEN** the response is 500 with a `detail` that names the problem without any secret value

#### Scenario: No LLM call

- **WHEN** `GET /api/v1/config` or `GET /api/v1/context` is requested
- **THEN** no request is sent to any LLM provider or to Redis

### Requirement: Configuration endpoint

`GET /api/v1/config` SHALL return 200 with:

- `provider` and `model`: the configured provider (`LLM_PROVIDER`) and its default model (`LLM_MODEL`, or the first entry of its model list, or the catalog default);
- `providers`: the providers a request may use (registered and with an API key), the configured one first. Each entry SHALL have:
  - `name`;
  - `default_model`: the model used when a request sets none;
  - `models`: the models the provider offers, the default first, then the rest in the order of its model list (`ANTHROPIC_MODELS`, `OPENAI_MODELS`, `GEMINI_MODELS`), or in catalog order when the list is empty;
  - `fallbacks`: the fallback list of a request on that provider, in order, each entry with `provider` and `model`; empty without `LLM_PROVIDERS`;
- `cache_enabled`: whether a response cache is configured (`REDIS_URL` set). Redis is not contacted.

The response SHALL NOT contain any API key, key variable name, Redis URL, username or password.

#### Scenario: One provider configured

- **WHEN** only `ANTHROPIC_API_KEY` is set, with the default settings
- **THEN** `providers` has one entry, `anthropic`, with `default_model` `claude-haiku-4-5`, `models` equal to the five Anthropic catalog models in catalog order, and empty `fallbacks`

#### Scenario: Both providers with fallback

- **WHEN** both keys are set, `LLM_PROVIDER=anthropic` and `LLM_PROVIDERS=anthropic,openai`
- **THEN** `providers` lists `anthropic` then `openai`, anthropic's `fallbacks` is `[{"provider": "openai", "model": "gpt-4o-mini"}]`, and openai's is `[{"provider": "anthropic", "model": "claude-haiku-4-5"}]`

#### Scenario: Three providers

- **WHEN** the three keys are set and `LLM_PROVIDER=gemini`
- **THEN** `providers` lists `gemini` first, with `default_model` `gemini-3.5-flash-lite`, then `anthropic` and `openai`

#### Scenario: Models follow the list

- **WHEN** `OPENAI_MODELS=gpt-6.2-sol,gpt-4o-mini` and `OPENAI_API_KEY` is set
- **THEN** openai's `default_model` is `gpt-6.2-sol` and its `models` is `["gpt-6.2-sol", "gpt-4o-mini"]`

#### Scenario: Configured model outside the catalog

- **WHEN** `LLM_MODEL` names a model that passes the provider's name pattern but is not in the catalog
- **THEN** that model is the configured provider's `default_model` and the first entry of its `models`

#### Scenario: Cache configured

- **WHEN** `REDIS_URL` is set
- **THEN** `cache_enabled` is true and no field contains the URL or the credentials

### Requirement: Context endpoint

`GET /api/v1/context` SHALL return 200 with:

- `system_prompts`: an object with `with_examples` and `without_examples`, exactly the two system prompts `build_system_prompt()` builds;
- `examples`: the examples of the default prompt version (`load_examples()`, see `prompt-templates`), in order, each with `meeting_summary` and `estimation`.

#### Scenario: Prompts match what the LLM receives

- **WHEN** a client requests `GET /api/v1/context`
- **THEN** `system_prompts.with_examples` equals `build_system_prompt(True)` and `system_prompts.without_examples` equals `build_system_prompt(False)`

#### Scenario: Examples listed

- **WHEN** a client requests `GET /api/v1/context`
- **THEN** `examples` has as many entries as `load_examples()`, with the same summaries and estimations, in the same order

### Requirement: Config endpoints documented

Both routes SHALL appear in the OpenAPI schema under the `config` tag, with a summary and a response model.

#### Scenario: Routes in Swagger

- **WHEN** a client requests `GET /openapi.json`
- **THEN** it contains `GET /api/v1/config` and `GET /api/v1/context` with their response schemas
