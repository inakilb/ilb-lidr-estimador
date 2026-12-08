# Spec

## Purpose

Defines where the HTTP API's request and response models live (`app/schemas/estimation.py`, as in the course's `session_2`), how the router uses them, and that moving them did not change the API contract. Also defines where the data classes the services return or share live (`app/schemas/results.py`, `app/schemas/providers.py`), and that `app/schemas` never depends on `app/services`.

## Requirements

### Requirement: Schemas in their own module

The request and response models of the HTTP API (`EstimationRequest`, `TokenUsage`, `EstimationResponse` and `ErrorResponse`) SHALL be defined in `app/schemas/estimation.py`, inside an `app/schemas` package with an `__init__.py`. `app/routers/estimations.py` SHALL import them from there and SHALL NOT define Pydantic models of its own.

#### Scenario: Router imports the schemas

- **WHEN** `app/routers/estimations.py` is read
- **THEN** it imports the four models from `app.schemas.estimation` and contains no `BaseModel` subclass

#### Scenario: Package importable

- **WHEN** `app.schemas.estimation` is imported in an environment with no configuration
- **THEN** the import succeeds without reading settings or calling any LLM

### Requirement: API contract unchanged by the move

Moving the schemas SHALL NOT change the HTTP API: apart from the new minimum length on `transcription` (see `estimate-endpoint`), which changes that field's `minLength` and description, the OpenAPI schema produced by the application SHALL be identical before and after the move, and the request validation and response fields SHALL behave as specified in `estimate-endpoint`.

#### Scenario: Same OpenAPI schema

- **WHEN** `/openapi.json` is generated before and after the change
- **THEN** both documents are identical except for the `transcription` field: `minLength` changes from 1 to 50, and its description now states the minimum

### Requirement: Data classes outside the services

The data classes that the services return or share SHALL be defined in `app/schemas/`, not in `app/services/`:

- `app/schemas/results.py`: `EstimationResult`, `EstimationEvaluation`, `FallbackInfo`, `FailedAttempt` and `CachedCall`;
- `app/schemas/providers.py`: `ProviderInfo` and `CallInfo`.

They SHALL keep their fields, defaults and properties, and stay frozen dataclasses. The services SHALL import them from these modules and SHALL NOT re-export them. Exceptions, classes with behaviour (such as `EstimationStream` and the cache clients) and private implementation state of a service MAY stay in that service.

#### Scenario: Services define no shared data classes

- **WHEN** `app/services/llm_service.py` and `app/services/evaluation.py` are read
- **THEN** neither defines `EstimationResult`, `EstimationEvaluation`, `FallbackInfo`, `FailedAttempt`, `CachedCall`, `ProviderInfo` or `CallInfo`, and both import the ones they use from `app.schemas.results` or `app.schemas.providers`

#### Scenario: Classes unchanged by the move

- **WHEN** an `EstimationResult` is built with the same arguments before and after the move
- **THEN** it has the same fields and defaults, is immutable, and `EstimationResponse.from_result()` returns the same response

### Requirement: Schemas independent of the services

No module in `app/schemas/` SHALL import from `app/services/`, so the API contract can be imported, and the services can import it, without loading the services or creating an import cycle.

#### Scenario: Importing the API contract loads no service

- **WHEN** `app.schemas.estimation` is imported in a fresh Python interpreter
- **THEN** no module under `app.services` is loaded

#### Scenario: No service import in schemas

- **WHEN** the modules of `app/schemas/` are read
- **THEN** none of them imports from `app.services`
