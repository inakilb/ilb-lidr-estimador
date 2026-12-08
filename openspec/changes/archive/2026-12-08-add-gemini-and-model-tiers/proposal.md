# Proposal

## Why

The service offers two providers with two cheap models each. Before session 4, the user wants:

- Gemini as a third provider. `GEMINI_API_KEY` is already set in their `.env`.
- A choice of cheap, mid-range and frontier models for every provider, selected from `.env` rather than in code.

Comparing estimations across tiers and providers is the point of the chat's options and comparison report.

## What Changes

- **Gemini provider.**
  - `gemini` is registered next to `anthropic` and `openai`: LiteLLM prefix `gemini/`, key `GEMINI_API_KEY`.
  - It is accepted wherever a provider is named: `LLM_PROVIDER`, `LLM_PROVIDERS` (fallback), the request's `provider`, `/config`, and the chat.
  - Its request differs from the other two: a plain system message, `max_completion_tokens`, and implicit prompt caching. That means no `cache_control` and no `prompt_cache_key`.
- **Eleven new catalog models, fifteen in total**, all confirmed on 2026-12-07 through each provider's models-list endpoint:

  | Provider | Cheap | Mid | Frontier |
  |---|---|---|---|
  | anthropic | `claude-haiku-4-5`, `claude-haiku-5-5` | `claude-sonnet-5-5`, `claude-sonnet-5` | `claude-opus-5-5` |
  | openai | `gpt-4o-mini`, `gpt-6-luna` | `gpt-6.2-sol`, `gpt-6.1-sol` | `gpt-6.2-astra` |
  | gemini | `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite` | `gemini-4-hydrogen`, `gemini-3.8-flash` | `gemini-4-carbon` |

  Each model has its list prices and request options. Every thinking model runs at low effort (`output_config.effort`, `reasoning_effort`, or Gemini's `thinkingLevel` through LiteLLM). The Flash-Lite models keep their default `minimal` thinking, which is already below low. Claude Fable 5.2 and Gemini 4 Neon are out of scope, deferred by the user.
- **Dated prices.** A catalog model can carry a dated price change. `gemini-3.8-flash` costs $0.75 / $3.75 until 2026-12-31 and $1.50 / $7.50 from 2027-01-01, so cost estimates stay right after the introductory price ends.
- **Model lists per provider in `.env`:** `ANTHROPIC_MODELS`, `OPENAI_MODELS`, `GEMINI_MODELS`, each comma-separated.
  - The first entry is the provider's default model.
  - The list is what the API accepts as a request's `model`, and what `/config` and the chat offer, in that order.
  - Every entry must be a catalog model of that provider, otherwise startup fails, naming the variable and the entry.
  - An empty list means all of the provider's catalog models, with the catalog default first.
  - `LLM_MODEL` stays as an override of the configured provider's default.
- **Template and docs.** `.env.example` gains `GEMINI_API_KEY` and the three lists. The README and CLAUDE.md document the providers, the tiers and the configuration.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `model-catalog`: fifteen models across three providers, a Gemini default model (`gemini-3.5-flash-lite`) and name pattern (`^gemini-`), and dated price changes.
- `app-config`:
  - `gemini` is a valid provider, and `GEMINI_API_KEY` is read;
  - new requirement for the per-provider model lists (validation, defaults);
  - `LLM_MODEL`'s default comes from the provider's list;
  - the template lists the new variables.
- `llm-estimation-service`:
  - `gemini` is registered, with its request shape and usage;
  - the supported models and their options;
  - prompt caching on Gemini;
  - the gateway's model names include `gemini/…`.
- `request-options`:
  - `provider` accepts `gemini`;
  - a provider's default model is the first entry of its list;
  - `model` must be one of the provider's offered models.
- `provider-fallback`: each fallback entry uses that provider's default model from its list.
- `config-endpoints`: `models` follows the provider's list order, default first, instead of alphabetical order.

## Impact

- **Code:**
  - `app/model_catalog.py`: entries, Gemini default and pattern, dated prices.
  - `app/config.py`: `LLMProvider`, `gemini_api_key`, the three lists and their validation.
  - `app/services/llm_service.py`:
    - the `gemini` registration and its `_call_kwargs()` branch;
    - `default_model()` and `provider_models()` from the lists;
    - model validation against the offered list;
    - cost on the current date.
  - `app/schemas/estimation.py`: the request field descriptions.
- **Chat:** no code change expected. Providers and models come from `/config`.
- **API:** additive. `provider` accepts `gemini`. The set of accepted models now depends on the lists; with them empty, all catalog models are accepted, as today.
- **Tests:**
  - catalog consistency for the fifteen models;
  - settings for the lists and Gemini;
  - Gemini requests, usage and streams through the `_completion` seam, with new helpers for Gemini-shaped LiteLLM responses;
  - per-model request options;
  - request validation against the lists;
  - fallback with three providers;
  - `/config` ordering.
- **Live check:** one short estimation per new model. It needs the user's OK, because it is a paid call: about $0.60 in total at list prices.
- **Costs to know:** frontier models cost about 4 to 8 times a mid model per estimation (≈ $0.07 for Opus 5.5 and Gemini 4 Carbon, ≈ $0.14 for GPT-6.2 Astra).
