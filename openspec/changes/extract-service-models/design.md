# Design

## Context

`app/services/llm_service.py` defines six frozen dataclasses (`EstimationResult`, `FailedAttempt`, `FallbackInfo`, `CachedCall`, `CallInfo`, `ProviderInfo`) and `app/services/evaluation.py` defines `EstimationEvaluation`. `app/schemas/estimation.py` imports `EstimationResult` and `EstimationEvaluation` from those services to build the API responses (`EstimationResponse.from_result()`, `CacheInfo.from_result()`, `FallbackResponse.from_result()`, `EstimationValidation.from_evaluation()`). Importing the API contract therefore imports LiteLLM and the whole LLM service.

The next change (`add-prompt-templates`) adds `app/prompts/loader.py`, which `llm_service` imports and which should take an `EstimationRequest`. With the current imports that is a cycle: `app.schemas.estimation` → `app.services.llm_service` → `app.prompts.loader` → `app.schemas.estimation`. The user's rule is that models and data classes live outside the services.

## Goals / Non-Goals

**Goals:**

- Every shared data class lives in `app/schemas/`; services only hold behaviour.
- `app/schemas/` never imports `app/services/`.
- Pure move: same classes, same fields, same behaviour, same API.

**Non-Goals:**

- No conversion to Pydantic models and no field changes.
- No move of exceptions, `EstimationStream`, the cache classes (`ResponseCache`, `RedisResponseCache`, `CacheUnavailable`) or private state (`_StreamProgress`, `_CachePlan`).
- No change to `app/model_catalog.py`, which is already outside the services.

## Decisions

### Two modules by topic

- `app/schemas/results.py`: what an estimation produces: `EstimationResult` and the data it carries (`EstimationEvaluation`, `FallbackInfo`, `FailedAttempt`, `CachedCall`).
- `app/schemas/providers.py`: data about calling a provider: `ProviderInfo` (LiteLLM prefix and key field, the values of `PROVIDERS`) and `CallInfo` (the logged metadata of one call).

`app/schemas/estimation.py` stays the HTTP contract (Pydantic) and imports from `results.py`. Alternatives: everything in `app/schemas/estimation.py` (mixes the HTTP contract with internal data and makes the file much longer), or a new `app/models/` package (a second place for models when `app/schemas/` already exists). The user chose a dedicated module in `app/schemas/`.

`EstimationResult` refers to `CachedCall` and `FallbackInfo` with string annotations today because they are defined after it; in the new module they are defined first and the annotations become plain types.

### What stays in the services

- Exceptions (`LLMServiceError` and its subclasses): they are part of the service's interface and carry behaviour such as `retryable` and `reason`; the router imports them from the service.
- `EstimationStream`: an iterator with `close()` and `.result`, behaviour rather than data.
- Cache classes: `ResponseCache` is the protocol the service depends on, `RedisResponseCache` is a client, `CacheUnavailable` is an exception.
- `_StreamProgress` (mutable state of one stream) and `_CachePlan` (the cache decision of one request): private, never returned or shared.

### No re-exports

The services do not import the moved names "for compatibility": each class has one home, and callers (service, schemas, tests) import it from there. Re-exports would hide the dependency direction this change is meant to fix. Tests that used `svc.EstimationResult`, `svc.ProviderInfo` or `svc.FailedAttempt` change their imports.

### Guard against regressions

A test imports `app.schemas.estimation` in a fresh interpreter (`subprocess`, as the existing chat import test does) and asserts that no `app.services` module is loaded; another reads the `app/schemas/` sources and rejects any `app.services` import.

## Risks / Trade-offs

- [A missed import breaks at run time] → the full test suite imports every module; ruff flags unused imports left behind.
- [Pickled or cached objects referring to the old module path] → none: the response cache stores JSON built from the fields, not pickled dataclasses, so existing Redis entries stay valid.

## Migration Plan

Pure refactor in one commit; rollback is reverting it. Cached entries are unaffected.

## Open Questions

None.
