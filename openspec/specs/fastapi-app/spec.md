# Spec

## Purpose

Defines the FastAPI application in `app/main.py`: API metadata for the Swagger documentation, the estimations and config routers mounted under `/api/v1`, the `GET /health` endpoint (ok or degraded, without calling the LLM), the root redirect to `/docs`, and logging configured from `LOG_LEVEL` at startup.

## Requirements

### Requirement: Application and API documentation

`app/main.py` SHALL define the FastAPI application as `app`, with a title, a description of the service (CAG software estimator: transcription in, estimation out) and a version. The interactive documentation SHALL be served at `/docs` (Swagger UI), and the OpenAPI schema at `/openapi.json`.

#### Scenario: Swagger available

- **WHEN** a client requests `GET /docs`
- **THEN** the response is 200 and serves the Swagger UI

#### Scenario: API metadata

- **WHEN** a client requests `GET /openapi.json`
- **THEN** the schema contains the configured title, description and version

### Requirement: Estimations router mounted

The application SHALL include the estimations router with the prefix `/api/v1`, so that the estimation operation is served at `POST /api/v1/estimate`. The hello-world routes (`GET /items/{item_id}`) SHALL be removed.

#### Scenario: Estimate route reachable

- **WHEN** a client sends `POST /api/v1/estimate` with an empty body
- **THEN** the response is 422 from the request validation, not 404

#### Scenario: Scaffold routes removed

- **WHEN** a client requests `GET /items/1`
- **THEN** the response is 404

### Requirement: Config router mounted

The application SHALL include the config router (`app/routers/config.py`) with the prefix `/api/v1`, so that `GET /api/v1/config` and `GET /api/v1/context` are served next to the estimation routes. The estimations router SHALL keep serving `POST /api/v1/estimate`, and SHALL also serve `POST /api/v1/estimate/stream`.

#### Scenario: Config routes reachable

- **WHEN** a client requests `GET /api/v1/config` and `GET /api/v1/context` with a valid configuration
- **THEN** both responses are 200, not 404

#### Scenario: Stream route reachable

- **WHEN** a client sends `POST /api/v1/estimate/stream` with an empty body
- **THEN** the response is 422 from the request validation, not 404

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

### Requirement: Root redirect

`GET /` SHALL redirect to `/docs` and SHALL NOT appear in the OpenAPI schema.

#### Scenario: Base URL opens the documentation

- **WHEN** a client requests `GET /` without following redirects
- **THEN** the response is a redirect whose `Location` is `/docs`

### Requirement: Logging from configuration

At startup the application SHALL configure structured logging (see `structured-logging`): JSON when `APP_ENV` is `production` and console output otherwise, with the `app` loggers at `LOG_LEVEL`. It SHALL add the request ID middleware to the application. If the configuration is invalid, the application SHALL still start, use INFO level with console output, and log the configuration problem as an `invalid_configuration` event.

#### Scenario: Configured level applied

- **WHEN** the application starts with `LOG_LEVEL=WARNING`
- **THEN** the `app` logger's effective level is WARNING

#### Scenario: Startup with invalid configuration

- **WHEN** the application starts and the configuration is invalid
- **THEN** startup succeeds, the `app` logger uses INFO level, and an `invalid_configuration` event naming the problem (without secret values) is logged

#### Scenario: Production renderer selected

- **WHEN** the application starts with `APP_ENV=production`
- **THEN** its log lines are JSON objects
