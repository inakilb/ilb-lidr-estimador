# Tasks

## 1. New schema modules

- [x] 1.1 Create `app/schemas/results.py` with `EstimationEvaluation`, `FailedAttempt`, `FallbackInfo`, `CachedCall` and `EstimationResult`, moved unchanged (fields, defaults, docstrings, properties), with plain type annotations instead of forward-reference strings
- [x] 1.2 Create `app/schemas/providers.py` with `ProviderInfo` and `CallInfo`, moved unchanged

## 2. Services and schemas use the new modules

- [x] 2.1 `app/services/evaluation.py`: remove `EstimationEvaluation` and import it from `app.schemas.results`
- [x] 2.2 `app/services/llm_service.py`: remove the six data classes and import them from `app.schemas.results` and `app.schemas.providers`; update the module docstring where it names them
- [x] 2.3 `app/schemas/estimation.py`: import `EstimationResult` and `EstimationEvaluation` from `app.schemas.results`, no import from `app.services`

## 3. Tests

- [x] 3.1 Update the imports in `tests/test_estimations.py`, `tests/test_llm_service.py` and `tests/test_logging.py`
- [x] 3.2 Add tests: importing `app.schemas.estimation` in a fresh interpreter loads no `app.services` module; no module in `app/schemas/` imports `app.services`; the services do not define the moved classes
- [x] 3.3 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`

## 4. Docs

- [x] 4.1 CLAUDE.md: add `app/schemas/results.py` and `app/schemas/providers.py` to the target architecture and state the rule that data classes live in `app/schemas/`
