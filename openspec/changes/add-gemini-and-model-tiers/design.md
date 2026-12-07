# Design

## Context

Today:

- **Providers.** `PROVIDERS` registers `anthropic` and `openai`.
- **Catalog.** `app/model_catalog.py` has four models (two per provider), a default model and a name pattern per provider.
- **Model choice.** `LLM_MODEL` picks the configured provider's model. Other providers use `DEFAULT_MODELS`. A request's `model` must be a catalog model of its provider.
- **Who reads it.** `/config` and the chat read the providers and models from the service (`available_providers()`, `default_model()`, `provider_models()`, `fallback_order()`). They need no change when the data changes.

Decisions taken while exploring (2026-12-07):

- Gemini becomes the third provider.
- **Option A**, per-provider model lists in `.env`, first entry = default.
- The fifteen models below.
- Low effort on every thinking model.
- Fable 5.2 and Gemini 4 Neon are deferred.

The model IDs were confirmed through each provider's models-list endpoint. The prices come from the providers' official pricing pages, read the same day.

LiteLLM 1.111.0 (checked in its source) already handles what Gemini needs:

- `reasoning_effort` maps to Gemini 3+'s `thinkingLevel` (`low` → `low`) for all five Gemini models;
- `prompt_tokens` includes `cachedContentTokenCount`, reported as `prompt_tokens_details.cached_tokens`;
- `completion_tokens` includes the thinking tokens (`thoughtsTokenCount`);
- the response `id` is Gemini's `responseId`;
- `max_completion_tokens` is accepted, and so is `reasoning_effort`.

## Goals / Non-Goals

**Goals:**

- Gemini works like the other two providers: blocking and streamed calls, cache, fallback, `/config`, chat, cost and logs.
- Cheap, mid-range and frontier models for every provider, priced and with the right request options.
- The set of models offered and each provider's default are chosen in `.env`, validated at start-up.

**Non-Goals:**

- Fable 5.2 and Gemini 4 Neon, deferred by the user.
- Gemini explicit context caching (storage-billed cached content): implicit caching is enough here.
- Per-request effort selection: effort stays a per-model catalog option.
- Live-model tests in CI: CI stays offline, and the existing live job keeps using Anthropic only.
- Batch, flex or priority tiers.

## Decisions

### 1. The catalog: fifteen models, low effort, dated prices

Prices in USD per million tokens: input / output / cache write / cache read.

| Model | Prices | Request options |
|---|---|---|
| `claude-haiku-4-5` | 1 / 5 / 1.25 / 0.10 | none (unchanged) |
| `claude-haiku-5-5` | 0.10 / 0.50 / 0.125 / 0.01 | `output_config.effort` low (unchanged) |
| `claude-sonnet-5-5` | 2 / 10 / 2.50 / 0.10 | `output_config.effort` low |
| `claude-sonnet-5` | 2 / 10 / 2.50 / 0.20 | `output_config.effort` low |
| `claude-opus-5-5` | 4 / 20 / 5 / 0.20 | `output_config.effort` low |
| `gpt-4o-mini` | 0.15 / 0.60 / 0.15 / 0.075 | none (unchanged) |
| `gpt-6-luna` | 0.10 / 0.50 / 0.125 / 0.01 | `reasoning_effort` low (unchanged) |
| `gpt-6.2-sol` | 2 / 10 / 2.50 / 0.10 | `reasoning_effort` low |
| `gpt-6.1-sol` | 2 / 10 / 2.50 / 0.10 | `reasoning_effort` low |
| `gpt-6.2-astra` | 8 / 40 / 10 / 0.40 | `reasoning_effort` low |
| `gemini-3.5-flash-lite` | 0.30 / 2.50 / 0.30 / 0.03 | none: default thinking `minimal` |
| `gemini-3.1-flash-lite` | 0.25 / 1.50 / 0.25 / 0.025 | none: default thinking `minimal` |
| `gemini-4-hydrogen` | 1.50 / 7.50 / 1.50 / 0.075 | `reasoning_effort` low → `thinkingLevel` low |
| `gemini-3.8-flash` | 0.75 / 3.75 / 0.75 / 0.075, then from 2027-01-01 1.50 / 7.50 / 1.50 / 0.15 | `reasoning_effort` low |
| `gemini-4-carbon` | 4 / 20 / 4 / 0.20 | `reasoning_effort` low |

Notes on the table:

- **Gemini.** Its implicit caching has no write premium, so cache writes are priced as input. Its cache price is the context-caching rate; storage is billed only for explicit caches, which are not used.
- **Anthropic.** The 5.5 models read the cache at 0.05×.
- **OpenAI.** The cache-write rates come from OpenAI's pricing page, as for Luna today.
- **"Low or below".** The Flash-Lite models default to `minimal` thinking. Sending `low` would make them think more, so they get no option.
- **Order and patterns.** The catalog lists each provider's models from cheap to frontier. That order is what an empty model list offers. Gemini's default is `gemini-3.5-flash-lite` and its pattern is `^gemini-`.
- **Dated prices.** `ModelInfo` gains `price_changes: tuple[tuple[date, ModelPrices], ...]`, empty by default. `prices(model, on=None)` returns the prices in force on `on` (default: today, UTC). Only `gemini-3.8-flash` uses it.

  Alternatives considered:

  - Hard-coding the 2027 price: overstates three weeks of costs.
  - Leaving the introductory price: silently understates costs after 31 December.

  A cache hit's "saved cost" is stored when the estimation is generated, so it keeps the price of that day.

### 2. Model lists: parsed in `Settings`, used by the service

- **Parsing.** `Settings` gains `anthropic_models`, `openai_models` and `gemini_models` (`Annotated[list[str], NoDecode]`, default `[]`). A before-validator splits on commas, trims, drops empties and repeats, and keeps the order.
- **Checking.** A model validator checks every entry against the catalog: it must exist and belong to that provider. Otherwise it raises `ValueError` naming the field and the entry. The catalog is already imported by `app/config.py`, so this adds no new dependency.
- **Default model.** When `LLM_MODEL` is empty, `_check_provider` sets it to the first entry of the configured provider's list, or else `DEFAULT_MODELS`.
- **No key required.** The lists don't require the provider's key: a list for a provider without a key is simply unused. The user's `.env` can therefore keep all three lists while testing with fewer keys.
- **Service functions.** In `app/services/llm_service.py`:
  - `models_for(settings, provider)` returns the list, or the provider's catalog models in catalog order when the list is empty;
  - `default_model(settings, provider)` returns `LLM_MODEL` for the configured provider, else the first of `models_for()`;
  - `provider_models()` returns the default first, then the rest of `models_for()`.

  The off-catalog `LLM_MODEL` case keeps working as today: it is offered first.
- **Request validation.** `_resolve_settings()` validates a request's `model` against `provider_models(settings, provider)` instead of "any catalog model of the provider". The `UnsupportedModelError` message lists exactly that set. With empty lists, every catalog model of the provider is accepted, as today, plus the three-provider growth.

Alternatives considered:

- **(B)** One default per provider.
- **(C)** Tier variables.

Both were rejected in exploration. A list gives order, default and selection in one variable.

### 3. The Gemini provider

- **Registration.** `PROVIDERS["gemini"] = ProviderInfo(prefix="gemini", key_field="gemini_api_key")`. `LLMProvider` gains `"gemini"`, which also widens the request schema's `provider`, and `Settings` gains `gemini_api_key: SecretStr | None`.
- **Request.** `_call_kwargs()` gets a third branch:
  - a plain system message;
  - `max_completion_tokens=MAX_TOKENS`;
  - no `prompt_cache_key` and no `cache_control`.

  LiteLLM does not list `prompt_cache_key` as a Gemini parameter, and with `drop_params=False` it would be rejected. The catalog options are merged as today.
- **Streaming.** The stream sends `stream=True`. LiteLLM's Gemini parameter list does not include `stream_options`, so the first apply task checks whether LiteLLM accepts `stream_options={"include_usage": True}` for Gemini. Gemini streams carry usage metadata in their chunks anyway. If it is rejected, the Gemini branch omits it, and the stream tests cover usage arriving in the last chunk.
- **Usage, finish reasons, IDs, errors.** They need no Gemini-specific code. The existing `_normalised_usage()` already reads `prompt_tokens_details.cached_tokens` and subtracts it, and `completion_tokens` already includes thinking. LiteLLM maps finish reasons to OpenAI style and maps Gemini errors onto its OpenAI-style exception classes with `status_code`, so `_upstream_error()` and the fallback reasons apply as they are. Gemini's quota exhaustion arrives as 429 `RESOURCE_EXHAUSTED`, which is treated as `rate_limited` (retryable, eligible for fallback). That is acceptable because both lead to the next provider.
- **Debug output.** LiteLLM prints a "Provider List" notice when it looks up a model missing from its local price map, which is the case for the Gemini 4 models. `litellm.suppress_debug_info = True` is already set. Apply checks that nothing reaches stdout during a call; if something does, the lookup is silenced where it happens.

### 4. Tests

- **Helpers.** `helpers.gemini_response()` and `FakeGeminiStream` build Gemini-shaped LiteLLM objects: OpenAI-style choices, `prompt_tokens_details.cached_tokens`, thinking tokens folded into `completion_tokens`, and a `responseId`-style `id`. A `fake_gemini` fixture dispatches on the `gemini/` prefix, like the other two.
- **Coverage:**
  - catalog consistency: fifteen models, patterns, defaults, dated prices;
  - settings: lists, defaults, Gemini key, errors that name the entry;
  - the Gemini request shape;
  - per-model options for every model;
  - usage and cost for Gemini;
  - Gemini streaming;
  - request validation against the lists;
  - three-provider fallback;
  - `/config` order;
  - the chat offering `gemini` (through `TestClient`).

### 5. Live check

A short script, run once with the user's OK, sends one short estimation per new model through the service (`generate_estimation` with `provider`/`model`). It confirms that each provider accepts the request options: `output_config.effort` on Sonnet 5 and Opus 5.5, `reasoning_effort` low on Sol and Astra, `thinkingLevel` on the Gemini models. It reports tokens, cost and finish reason. The estimated cost is about $0.60 at list prices. The script lives in the session scratchpad, not in the repository: the user then checks the chat by hand.

## Risks / Trade-offs

- **[A provider rejects a request option for a new model]** → The live check in apply exercises every new model before the user tests. A rejected option becomes a catalog fix.
- **[Prices change again]** → Prices are documented as read on 2026-12-07 in a catalog comment. The dated-price mechanism handles announced changes. The cost is an estimate, labelled as such in the UI.
- **[`gemini-3.8-flash` doubles in price on 2027-01-01]** → This is handled by the dated price; the README mentions it.
- **[Frontier models are slower and pricier]** → Opus 5.5 and Gemini 4 Carbon cost ≈ $0.07 per estimation, Astra ≈ $0.14. Low effort limits the thinking tokens. The chat shows the cost of every call.
- **[`gpt-4o-mini` is deprecated by OpenAI]** → It stays the OpenAI catalog default as the course model. `OPENAI_MODELS` lets the user put `gpt-6-luna` first.
- **[Gemini 429 for quota vs rate limit is indistinguishable]** → Both are retryable and eligible for fallback, so the outcome is the same. The message says "rate limited".
- **[Model lists without the matching key]** → They are allowed by design and ignored until the key is set. `/config` only lists providers with a key.

## Migration Plan

This is additive. Without the new variables, behaviour is as today plus Gemini when its key is set. The user's `.env` gets the three lists from the exploration. Rollback means removing the variables and reverting the code.

## Open Questions

None.
