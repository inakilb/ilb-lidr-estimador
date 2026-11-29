# Design

## Context

- **`session_2_live`'s `EstimationRequest`** has 8 optional parameters. The user chose 3: `use_examples`, `evaluate` and `model`. The others are recorded for a later change.
- **The service today:** `generate_estimation(transcription, settings)` dispatches to `PROVIDERS[settings.llm_provider]`, uses `settings.llm_model`, and the provider functions call `build_system_prompt()`, which is cached with `lru_cache` and always includes the 7 examples.
- **`EstimationResult.evaluation`** is filled in `__post_init__` (change 5), and the response always has `validation`.
- **`app/model_catalog.py`** knows each model's provider, prices and request options. `Settings` is a pydantic model; its validator applies the provider/model consistency rules.
- **The router is thin** (step 5): it calls the service and maps errors through `_to_http_exception`.
- **Facts already measured:** the prompt without examples is about 900 tokens (step 7's ablation), below Haiku 4.5's 4,096-token caching minimum. The full prompt is 6,736 tokens.

## Goals / Non-Goals

**Goals:**

- Compare variants live from Swagger: with or without examples, another model of the same provider, evaluation on or off.
- Zero change for requests that don't use the options.
- All logic in the service; the router passes values through.

**Non-Goals:**

- `num_examples`, `max_tokens`, `thinking_budget`, `preprocessing`, `example_format`: a later change.
- Switching **provider** per request: `model` stays within the configured provider, because a per-request provider switch needs that provider's key and changes the error surface.
- A model outside the catalog per request, unlike `LLM_MODEL`. Only catalog models have known options and prices.

## Decisions

- **The request fields are plain Pydantic fields with defaults**: `use_examples: bool = True`, `evaluate: bool = True`, `model: str | None = None`.
  - `model` gets a `max_length` (100) and is trimmed; an empty string means "not set".
  - Each has a description, and `model` has examples from the catalog, so Swagger documents them.
  - The schema doesn't validate the model against the catalog: whether it is allowed depends on the configured provider, which the schema can't see.
- **The service signature:** `generate_estimation(transcription, settings=None, *, use_examples=True, evaluate=True, model=None)`.
  - The keyword-only options keep existing calls valid.
  - The router calls `generate_estimation(request.transcription, settings, use_examples=request.use_examples, evaluate=request.evaluate, model=request.model)`.
- **The model override reuses the settings instead of a new code path.**
  - `_resolve_settings(settings, model)` checks that `model` is in `model_catalog.MODELS` and that its provider equals `settings.llm_provider`; otherwise it raises `UnsupportedModelError`.
  - It then returns `settings.model_copy(update={"llm_model": model})`.
  - The provider functions already read `settings.llm_model` for the model ID, the catalog options and the prices, so they need no changes.
  - The check runs before any client is created, so a rejected model makes no network call.
  - The error message lists the allowed models: `model_catalog` entries with the same provider.
- **`UnsupportedModelError(LLMServiceError)` maps to 422** in `_to_http_exception`. It is a client error: the request asked for something this configuration can't serve, unlike 501, which means the server lacks a provider. One `isinstance` branch keeps the router as thin as before.
- **Prompt without examples:**
  - `build_system_prompt(use_examples: bool = True)`. It is still cached per argument (`lru_cache`), so both variants are built once and stay deterministic.
  - `INSTRUCTIONS` is split into an opening line (with or without "following the example estimations below …") and the shared rules, format and handling blocks. The no-examples variant has the same rules and output format, and no `<examples>` block.
  - Alternative: send the full instructions with an empty examples block. Rejected, because the model would be told to follow examples that aren't there.
  - Found during implementation: the shared output-format block also said "Write the whole estimation in Spanish, even though the examples are in English". That clause becomes a marker in `INSTRUCTIONS`, filled with the original words only when examples are included. The prompt without examples then contains no reference to examples, and the default prompt stays byte-for-byte identical to before (the provider requests were hashed before and after the change).
- **OpenAI cache key per variant:** `estimador-cag-system` with examples and `estimador-cag-system-no-examples` without. Requests with different prompts then don't share a routing key. On Anthropic, `cache_control` stays on the block either way; below the minimum it is simply ignored, with no error.
- **`evaluate`:**
  - `_build_result(..., evaluate)` passes `evaluation=evaluate_estimation(text) if evaluate else None` to `EstimationResult`.
  - The `__post_init__` auto-fill from change 5 is removed: the service now decides explicitly. The fake results in the tests either pass an evaluation or expect `None`.
  - The response's `validation` is `null` when the evaluation is `None`.
  - Alternative: keep evaluating and only hide it. Rejected, because "skip" should mean the work isn't done.
- **`EstimationResult.use_examples`, echoed in the response as `use_examples`.** When comparing two responses side by side, the response shows which prompt produced it. `model` already shows an override.
- **Logging:** the "Estimation generated" INFO line adds `use_examples` and the effective model. The evaluation line is logged only when an evaluation exists.

## Risks / Trade-offs

- [A model override within the provider still depends on that model being enabled for the account] → An upstream "model not found" stays a 502, as today. The catalog only guarantees that the service knows how to call the model.
- [Requests without examples are not cached] → Expected and documented. They are about 900 tokens, so they still cost less than a cached full prompt on a first call.
- [More request fields means more surface to keep consistent with future options] → The fields are grouped and documented. The future options (in memory, and listed in this proposal) would follow the same pattern: schema default, keyword argument to the service.
- [Removing the auto-fill in `__post_init__` changes how results are built] → Only the service builds real results. The tests are updated in this change.
