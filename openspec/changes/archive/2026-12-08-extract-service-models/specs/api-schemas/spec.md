# Spec

## ADDED Requirements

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
