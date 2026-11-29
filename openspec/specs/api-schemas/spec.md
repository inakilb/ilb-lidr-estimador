# Spec

## Purpose

Defines where the HTTP API's request and response models live (`app/schemas/estimation.py`, as in the course's `session_2`), how the router uses them, and that moving them did not change the API contract.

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
