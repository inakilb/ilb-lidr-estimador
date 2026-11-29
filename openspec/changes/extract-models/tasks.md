# Tasks

## 1. Baseline

- [x] 1.1 Record the baselines: the test count, a snapshot of `/openapi.json`, and a snapshot of `DEFAULT_MODELS`, `MODEL_PATTERNS`, `MODEL_REQUEST_OPTIONS` and `MODEL_PRICES_USD_PER_MTOK`

## 2. API schemas

- [x] 2.1 Create `app/schemas/__init__.py` (empty) and `app/schemas/estimation.py` with `MAX_TRANSCRIPTION_CHARS`, `EXAMPLE_TRANSCRIPTION`, `EstimationRequest`, `TokenUsage`, `EstimationResponse` (with `from_result`) and `ErrorResponse`, moved without changes
- [x] 2.2 Slim `app/routers/estimations.py`: import the schemas, and keep `router`, `RETRY_AFTER_SECONDS`, `settings_dependency`, `_to_http_exception` and `estimate`; update the module docstring
- [x] 2.3 Update `tests/test_transcripciones.py` to import `EstimationRequest` from `app.schemas.estimation`
- [x] 2.4 Add `MIN_TRANSCRIPTION_CHARS = 50`: the check after trimming in the validator (message states the minimum), documented in OpenAPI with `json_schema_extra={"minLength": 50}` (the field keeps `min_length=1`); keep the empty-value message
- [x] 2.5 Tests: lengthen the short transcriptions in `tests/test_estimations.py` (`"algo"`, `"  Necesitamos una web.  "`), and add cases for 49 characters after trimming (422, service not called, message mentions 50), 49 characters padded with spaces (422), and exactly 50 (accepted, trimmed)

## 3. Model catalog

- [x] 3.1 Create `app/model_catalog.py`: `ModelPrices`, `ModelInfo`, `MODELS` (4 models with the same prices and options), `DEFAULT_MODELS`, `MODEL_PATTERNS`, `request_options()` (returns a copy, `{}` if unknown) and `prices()` (`None` if unknown), with the explanatory comments moved from the service
- [x] 3.2 `app/config.py`: import `DEFAULT_MODELS` and `MODEL_PATTERNS` from the catalog, and remove the local tables
- [x] 3.3 `app/services/llm_service.py`: remove `MODEL_REQUEST_OPTIONS` and `MODEL_PRICES_USD_PER_MTOK`; use `model_catalog.request_options()` in both provider calls and `model_catalog.prices()` in `estimate_cost_usd`; update the module docstring (adding a model or provider)
- [x] 3.4 Create `tests/test_model_catalog.py` (derived tables equal the baseline values, defaults belong to their provider, patterns identify only their own provider, non-negative prices, `request_options` returns a copy, no tables left in config or the service)

## 4. Verification

- [x] 4.1 Run the full suite: everything passes, with only the `test_transcripciones.py` import changed in the existing tests
- [x] 4.2 Compare `/openapi.json` with the baseline snapshot: identical except the `transcription` field (`minLength` 1 → 50, description states the minimum)
- [x] 4.3 `ruff check .` and `ruff format --check .` pass
- [x] 4.4 The app starts (`uvicorn app.main:app`) and `/health` answers `ok`

## 5. Documentation

- [x] 5.1 README "Estructura": `app/schemas/estimation.py` and `app/model_catalog.py`; update the "Añadir un proveedor" steps to point at the catalog; in "Uso", state the 50-character minimum in the request description and the 422 row
- [x] 5.2 CLAUDE.md: the architecture block with the two modules (marked as additions), and how to add a model (one catalog entry) or a provider
