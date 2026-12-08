# Tasks

## 1. Checks before coding

- [x] 1.1 Check with a local LiteLLM call (no network: `mock_response` or a patched HTTP layer) whether `stream_options={"include_usage": True}` and `max_completion_tokens` are accepted for `gemini/...` with `drop_params=False`, and whether LiteLLM prints anything to stdout for the Gemini 4 models; record the outcome in the design if it differs

## 2. Catalog

- [x] 2.1 Add the eleven models to `app/model_catalog.py` with the prices and request options of the design table, ordered by provider from cheap to frontier, with a comment giving the date the prices were read
- [x] 2.2 Add the Gemini default (`gemini-3.5-flash-lite`) and pattern (`^gemini-`)
- [x] 2.3 Add dated price changes (`ModelInfo.price_changes`, `prices(model, on=None)` with today's UTC date by default) and the 2027-01-01 change of `gemini-3.8-flash`; make `estimate_cost_usd()` use the prices in force today
- [x] 2.4 Extend `tests/test_model_catalog.py`: fifteen models in order, five per provider, patterns, defaults, non-negative and ordered dated prices, the 31 Dec / 1 Jan prices of `gemini-3.8-flash`

## 3. Settings

- [x] 3.1 `app/config.py`: `LLMProvider` gains `gemini`, `gemini_api_key`; `anthropic_models`, `openai_models`, `gemini_models` (comma lists, trimmed, deduplicated, order kept) validated against the catalog with errors naming the field and entry; `LLM_MODEL` defaults to the first entry of the configured provider's list, else the catalog default; the other-provider `LLM_MODEL` check covers the Gemini pattern
- [x] 3.2 Extend `tests/test_config.py`: Gemini selected and missing key, list defaults and order, LLM_MODEL overriding a list, unknown and foreign entries, empty lists, lists without keys allowed, `LLM_PROVIDERS` with three providers and the unknown-provider cases now using `mistral`

## 4. Service

- [x] 4.1 Register `gemini` in `PROVIDERS` and add its `_call_kwargs()` branch (plain system message, `max_completion_tokens`, no cache parameters; stream options per task 1.1)
- [x] 4.2 Add `models_for()`; base `default_model()` and `provider_models()` on it; validate a request's `model` in `_resolve_settings()` against `provider_models()` with the allowed list in the message
- [x] 4.3 Update the request schema's `provider`/`model` descriptions in `app/schemas/estimation.py` (three providers, models from the lists)
- [x] 4.4 Test helpers: `gemini_response()`, `FakeGeminiStream`, a `fake_gemini` fixture
- [x] 4.5 Extend `tests/test_llm_service.py`: Gemini request shape, usage and cost (cached and thinking tokens), truncation, streaming, per-model options for all fifteen models, Gemini errors through `_upstream_error()`, request model validated against a list, defaults from the lists, three-provider fallback with a list default
- [x] 4.6 Extend the endpoint, config-endpoint and chat tests: `provider` `gemini` accepted and `mistral` rejected (422), `/config` with three providers and list order, the chat offering Gemini and its models

## 5. Template and docs

- [x] 5.1 `.env.example`: `GEMINI_API_KEY` and the three model lists (empty, with comments showing the tiers); update the template test
- [x] 5.2 README (Spanish): providers and the model table by tier with prices and approximate cost per estimation, the model-list variables in the configuration table, `gemini-3.8-flash`'s price change, Gemini in the fallback and options sections, status table
- [x] 5.3 CLAUDE.md: providers (three), catalog (fifteen models, dated prices), the model lists and their rules, the Gemini request branch, the variables table

## 6. Verification

- [x] 6.1 `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .` pass
- [x] 6.2 Live check with the user's OK (about $0.60): a scratchpad script sends one short estimation per new model through `generate_estimation()` and reports finish reason, tokens and cost; fix any rejected request option in the catalog
  - Outcome (2026-12-07/08): no request option rejected; 8 of the 11 new models answered (all Anthropic and OpenAI, both Gemini Flash-Lite). `gemini-4-hydrogen` and `gemini-3.8-flash` returned 503 "high demand" and `gemini-4-carbon` 429 (the user's Gemini key is on the free tier, which has no Carbon quota): their `thinkingLevel: low` is still unconfirmed live.
- [x] 6.3 Manual check by the user: the user's `.env` gets the three model lists; in the chat, every provider and its models appear in order, an estimation per tier works with metrics and cost, fallback to Gemini works, and `/config` shows the lists
