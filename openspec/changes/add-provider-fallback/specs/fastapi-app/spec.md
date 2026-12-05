# Spec

## MODIFIED Requirements

### Requirement: Health endpoint

The application SHALL expose `GET /health`, which answers 200 with a JSON body containing:

- `status`: `ok` when the configuration is valid, `degraded` when it is not;
- `version`;
- `environment`: the value of `APP_ENV`;
- `llm`: an object with `provider`, `model` and `fallbacks` (the configured primary's fallback list, in order, each entry with `provider` and `model`; empty when `LLM_PROVIDERS` sets no fallback), or `null` when the configuration is invalid;
- `cache`: `ok` when the response cache answers a ping, `unavailable` when it is configured but does not answer, `disabled` when `REDIS_URL` is empty; absent when the configuration is invalid;
- `detail`: only when degraded, a description of the configuration problem.

An unavailable cache SHALL NOT make `status` `degraded`, because estimations still work without it. The endpoint SHALL NOT call the LLM and SHALL NOT include any API key or Redis connection detail (`REDIS_URL`, `REDIS_USERNAME`, `REDIS_PASSWORD`).

#### Scenario: Healthy service

- **WHEN** the configuration is valid and a client requests `GET /health`
- **THEN** the response is 200 with `status` `ok`, the version, the environment, the configured provider and model, and the cache state

#### Scenario: Cache down

- **WHEN** `REDIS_URL` is set but Redis does not answer, or refuses the credentials
- **THEN** the response is 200 with `status` `ok` and `cache` `unavailable`

#### Scenario: No cache configured

- **WHEN** `REDIS_URL` is empty
- **THEN** `cache` is `disabled`

#### Scenario: Invalid configuration

- **WHEN** the configuration is invalid (for example, the selected provider's API key is missing) and a client requests `GET /health`
- **THEN** the response is 200 with `status` `degraded`, `llm` `null`, and a `detail` that names the problem without exposing any secret value

#### Scenario: No LLM call

- **WHEN** `GET /health` is requested
- **THEN** no request is sent to any LLM provider

#### Scenario: Fallback configured

- **WHEN** `LLM_PROVIDER=anthropic` and `LLM_PROVIDERS=anthropic,openai` are set with both keys
- **THEN** `llm.fallbacks` is `[{"provider": "openai", "model": "gpt-4o-mini"}]`; without `LLM_PROVIDERS`, `llm.fallbacks` is `[]`
