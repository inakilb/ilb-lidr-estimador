# Design

## Context

- `app/routers/estimations.py` defines the four Pydantic models, plus `MAX_TRANSCRIPTION_CHARS`, `EXAMPLE_TRANSCRIPTION` and `RETRY_AFTER_SECONDS`, next to the router, `settings_dependency`, `_to_http_exception` and the route. `EstimationResponse.from_result()` converts the service's `EstimationResult` dataclass.
- The course's `session_2` keeps its schemas in `app/schemas/estimation.py` (with an `app/schemas/__init__.py`).
- **The model catalog is split in two:**
  - `app/config.py` has `DEFAULT_MODELS` (provider → default model) and `MODEL_PATTERNS` (provider → regex), used by the `Settings` validator;
  - `app/services/llm_service.py` has `MODEL_REQUEST_OPTIONS` (model → extra request kwargs) and `MODEL_PRICES_USD_PER_MTOK` (model → four prices), used by the two provider functions and `estimate_cost_usd`.
- **Dependency direction today:** `llm_service` imports `config`; `config` imports nothing from `app`.
- Tests import `EstimationRequest` from the router in `test_transcripciones.py`. `test_estimations.py` patches `est.generate_estimation` and `est.get_settings` on the router module.

## Goals / Non-Goals

**Goals:**

- The HTTP contract in one module (`app/schemas/estimation.py`), as in the course.
- One file and one entry per model: provider, prices, options. Provider defaults and patterns are next to it.
- No behavior change, and an identical OpenAPI schema.

**Non-Goals:**

- Adding models or providers: this change only moves what exists.
- Moving `INSTRUCTIONS`, the prompt builders, the errors or the `EstimationResult` dataclass. They are service logic, not catalogs or API schemas.
- Moving the provider registry `PROVIDERS`: it maps provider names to functions inside the service. The catalog records which provider a model belongs to; the service decides how to call that provider.

## Decisions

- **`app/schemas/estimation.py` holds the four models and their constants.**
  - `MAX_TRANSCRIPTION_CHARS` and `EXAMPLE_TRANSCRIPTION` move with `EstimationRequest`, because they are part of its field definition.
  - `RETRY_AFTER_SECONDS` stays in the router: it belongs to the HTTP error mapping, not to a schema.
  - `app/schemas/__init__.py` stays empty, matching the other packages and `session_2`. Callers import from `app.schemas.estimation`.
- **`EstimationResponse.from_result()` moves with the schema.** It is how the response model is built from the service result, so it belongs with the model. The schema module therefore imports `EstimationResult` from the service. That is safe: the service doesn't import the schemas, so there is no cycle.
- **The router keeps HTTP-only code:** `router`, `RETRY_AFTER_SECONDS`, `settings_dependency`, `_to_http_exception` and `estimate`. It keeps importing `generate_estimation` and `get_settings` by name, so the tests that patch `est.generate_estimation` and `est.get_settings` keep working unchanged.
- **The catalog module is `app/model_catalog.py`, at the `app/` level.**
  - Both `config.py` and `services/llm_service.py` need it, so it can't live inside `services/`: then config would import the service layer, the wrong direction.
  - It imports nothing from `app`, so the order is catalog ← config ← service.
  - The name says "catalog" to avoid confusion with Pydantic "models".
- **Catalog shape:**
  - `ModelPrices` (frozen dataclass: `input`, `output`, `cache_write`, `cache_read`, all USD per million tokens);
  - `ModelInfo` (frozen dataclass: `provider`, `prices`, `request_options: dict`);
  - `MODELS: dict[str, ModelInfo]` with the 4 current models;
  - `DEFAULT_MODELS: dict[str, str]` and `MODEL_PATTERNS: dict[str, str]` per provider;
  - small accessors `request_options(model)` (an empty dict for unknown models) and `prices(model)` (`None` for unknown models).
  - Dataclasses rather than nested dicts give typo-safe attributes and one obvious place per field. The existing behavior for unknown model IDs (no extras, cost `None`) becomes the accessors' contract.
  - `request_options()` returns a copy, so a caller can't mutate the catalog.
- **`config.py` imports `DEFAULT_MODELS` and `MODEL_PATTERNS` from the catalog** and keeps its validator logic unchanged. `llm_service.py` drops its two tables. It calls `model_catalog.request_options(model)` in both provider calls, and `estimate_cost_usd` reads `model_catalog.prices(model)`. The comments that explained the per-model choices (low effort for Haiku 5.5 and Luna, no cache-write premium on OpenAI) move into the catalog next to the entries.
- **Proving no behavior change:**
  - the full existing suite passes, with only the import in `test_transcripciones.py` changed;
  - `/openapi.json` from the app is identical before and after (a JSON snapshot taken before the refactor);
  - a snapshot of the old tables (defaults, patterns, options, prices) is compared with the catalog's derived values.
- **`tests/test_model_catalog.py`, new:**
  - the derived tables equal the expected values for the 4 models;
  - each default belongs to its provider;
  - each model matches only its own provider's pattern;
  - prices are non-negative;
  - `request_options()` returns a copy;
  - `config.py` and `llm_service.py` no longer define their own tables (checked on the source text).

- **Minimum length of 50 characters, after trimming** (`MIN_TRANSCRIPTION_CHARS = 50` in the schema module, next to `MAX_TRANSCRIPTION_CHARS`).
  - Same number as the course's `session_2` (`min_length=50`), but measured on the trimmed text, because surrounding spaces shouldn't help a request pass. The check runs in the existing `field_validator`, which already trims, and it raises "transcription must be at least 50 characters (after trimming)".
  - The limit is **documented** in OpenAPI and Swagger with `json_schema_extra={"minLength": MIN_TRANSCRIPTION_CHARS}`, and the field keeps `min_length=1`.
  - First implemented as `Field(min_length=50)`, but Pydantic checks that on the **raw** value before the validator. A blank `"   "` then got the generic "at least 50 characters" instead of "must not be empty", and 49 raw characters got a different message than 49 padded with spaces. Enforcing the rule only in the validator gives one message per case.
  - The old "empty or whitespace-only" rule is now a special case of the minimum. The separate empty-check message stays, so a blank input still gets the clearer error.
  - The rule lives only in the HTTP schema. `llm_service.build_user_message` keeps rejecting only empty input: the service is a library function, and its spec doesn't ask for a minimum.
  - Alternative: make the minimum configurable through settings. Rejected: the course uses a fixed value, and it is one constant.

## Risks / Trade-offs

- [The 50-character minimum rejects very short but valid requests ("App de notas con login.")] → 50 characters is about one sentence. The 422 message states the limit, and the constant is easy to change.

- [More modules for a small app] → Each move has a clear reason: the course layout for schemas, one place per model for the catalog. Both modules are small and documented in CLAUDE.md.
- [The schema module importing the service dataclass couples them] → One-directional and limited to `from_result()`. The alternative, a conversion function in the router, is the step 5 code we just moved out.
- [Tests or users importing the old names from their previous modules] → Inside the repo, only `test_transcripciones.py` does, and it is updated. Nothing outside the repo imports this code.
