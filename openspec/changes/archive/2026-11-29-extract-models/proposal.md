# Proposal

## Why

Two kinds of "models" are scattered across the code:

- **The Pydantic API models** (`EstimationRequest`, `TokenUsage`, `EstimationResponse`, `ErrorResponse`) live inside `app/routers/estimations.py`, next to the route. The course's `session_2` branch keeps them in their own module (`app/schemas/estimation.py`), which separates the HTTP contract from the routing code and makes the schemas reusable.
- **The LLM model catalog** is split across two files: `DEFAULT_MODELS` and `MODEL_PATTERNS` in `app/config.py`, and `MODEL_REQUEST_OPTIONS` and `MODEL_PRICES_USD_PER_MTOK` in `app/services/llm_service.py`. Adding or changing a model (for example a new Haiku, or Gemini later) means editing both and keeping them consistent by hand.

This is the third improvement from the branch comparison. It is a refactor plus one intentional behavior change: the course's `session_2` requires transcriptions of at least 50 characters, while ours accepts anything non-empty. A few words ("una web") can't be estimated meaningfully, and they cost an LLM call.

## What Changes

- **New package `app/schemas/`** (`__init__.py` and `estimation.py`), as in `session_2`. It holds `EstimationRequest` (with `MAX_TRANSCRIPTION_CHARS` and the Swagger example), `TokenUsage`, `EstimationResponse` (including `from_result()`) and `ErrorResponse`. `app/routers/estimations.py` imports them and keeps only the router, the settings dependency, the error mapping and the route.
- **New module `app/model_catalog.py`**, the single place that describes the supported LLM models:
  - one entry per model (`ModelInfo`: provider, list prices, extra request options);
  - the default model and the model-name pattern per provider.
  - `app/config.py` takes the defaults and patterns from it, and `app/services/llm_service.py` takes the request options and prices from it. Adding a model means adding one entry to this file.
- **Minimum transcription length:** `EstimationRequest` rejects transcriptions shorter than **50 characters after trimming** (constant `MIN_TRANSCRIPTION_CHARS`), with a 422 that states the minimum. This matches `session_2`'s `min_length=50`, and the OpenAPI schema shows `minLength: 50`. Empty and whitespace-only values are still rejected; they are simply below the minimum now. The LLM service itself is unchanged.
- **Tests:** imports updated to the new modules, plus `tests/test_model_catalog.py` for the catalog's consistency: every default model is in the catalog under its own provider, every model matches its provider's pattern and no other provider's, and the prices are complete.
- **Docs:** README "Estructura" and CLAUDE.md (architecture block, and how to add a model or provider) show the two new modules.

**The only behavior change is the minimum length.** Everything else stays the same: the requests sent, the options, costs, defaults, configuration validation, and the response contract. The existing tests pass with only import updates, plus longer texts in the three endpoint tests that used very short transcriptions (`"algo"`, `"Necesitamos una web."`), and new tests for the minimum.

## Capabilities

### New Capabilities

- `api-schemas`: where the request and response models of the HTTP API live, and how the router uses them.
- `model-catalog`: the single source of truth for supported LLM models (provider, prices, request options) and for each provider's default model and name pattern.

### Modified Capabilities

- `estimate-endpoint`: the "Request schema" requirement adds the 50-character minimum after trimming. app-config and llm-estimation-service requirements still hold word for word.

## Impact

- New: `app/schemas/__init__.py`, `app/schemas/estimation.py`, `app/model_catalog.py`, `tests/test_model_catalog.py`.
- Changed: `app/routers/estimations.py`, `app/config.py`, `app/services/llm_service.py`, `tests/test_transcripciones.py`, README.md, CLAUDE.md.
- The course's required paths are all kept. The new modules are additions, like `session_2`'s `schemas/`.
- No new dependencies. The OpenAPI schema (`/openapi.json`) must stay identical apart from the `transcription` field: `minLength` 1 becomes 50, and its description states the minimum.
- README: the request and error-code descriptions mention the 50-character minimum.
