# Proposal

## Why

The services define the data classes they return: `EstimationResult`, `FallbackInfo`, `FailedAttempt`, `CachedCall`, `CallInfo` and `ProviderInfo` live in `app/services/llm_service.py`, and `EstimationEvaluation` in `app/services/evaluation.py`. As a result `app/schemas/estimation.py` imports two services just to read those types, so loading the API contract loads LiteLLM and the whole service. It also blocks the next session 4 change: the prompt loader must accept an `EstimationRequest`, and `llm_service` will import the loader, which would close an import cycle (`schemas` → `llm_service` → `loader` → `schemas`). The project rule is that models and data classes live outside the services.

## What Changes

- New `app/schemas/results.py` with the result data classes: `EstimationResult`, `EstimationEvaluation`, `FallbackInfo`, `FailedAttempt` and `CachedCall`.
- New `app/schemas/providers.py` with the provider call data classes: `ProviderInfo` (a provider's LiteLLM prefix and key setting) and `CallInfo` (the metadata of one provider call that is logged).
- The classes move unchanged (same fields, defaults, frozen dataclasses, `FallbackInfo.requested` and `EstimationEvaluation.failed` properties). `app/services/llm_service.py`, `app/services/evaluation.py`, `app/schemas/estimation.py` and the tests import them from their new modules; the services do not re-export them.
- `app/schemas/` no longer imports anything from `app/services/`.
- Exceptions, behaviour classes (`EstimationStream`, the cache clients) and private implementation state (`_StreamProgress`, `_CachePlan`) stay in their services.
- CLAUDE.md lists the new modules and the rule.

No behaviour change: the API, the stream route, the chat, the cache entries and the logs are the same.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `api-schemas`: adds the internal data classes' home (`app/schemas/results.py`, `app/schemas/providers.py`) and the rule that `app/schemas` does not depend on `app/services`.

## Impact

- Code: two new modules in `app/schemas/`; `app/services/llm_service.py` and `app/services/evaluation.py` lose their data classes; `app/schemas/estimation.py` changes its imports.
- Tests: `tests/test_estimations.py`, `tests/test_llm_service.py` and `tests/test_logging.py` import the moved classes from their new modules; a new test checks that importing `app.schemas.estimation` loads no service module.
- No dependency, configuration or Docker change.
