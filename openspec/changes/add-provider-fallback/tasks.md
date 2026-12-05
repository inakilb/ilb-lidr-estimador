# Tasks

## 1. Settings

- [ ] 1.1 `Settings.llm_providers` (comma-separated, spaces stripped, `LLMProvider` names), validated in `_check_provider` (no duplicates, `LLM_PROVIDER` in the list, every listed provider's key set); `.env.example` entry; `conftest.py` clears the variable
- [ ] 1.2 Config tests: empty, ordered list with spaces, primary missing, unknown or repeated name, listed provider without a key; no value in the errors

## 2. Service (`app/services/llm_service.py`)

- [ ] 2.1 `LLMUpstreamError.reason` set in `_upstream_error()` (table in the design); `FALLBACK_REASONS`
- [ ] 2.2 `FailedAttempt` and `FallbackInfo` (requested provider and model, reason, attempts); `EstimationResult.fallback`; `fallback_from` threaded to `_build_result` and logged in `estimation_generated`
- [ ] 2.3 `_fallback_targets(configured, requested)` (configured order, the request's provider removed, default models); `_log_fallback(...)` logging `llm_fallback`
- [ ] 2.4 `_attempt(...)` (cache plan, hit or call, store) and the generate loop over the targets in `generate_estimation()`
- [ ] 2.5 Streams: `_attempt_stream(...)` and `_fallback_stream(...)` (walk only before the first delta, never on close), used by `stream_estimation()` when the fallback list is not empty

## 3. API and health

- [ ] 3.1 `EstimationResponse.fallback` (requested provider and model, reason, attempts) or `null`; `/health` `llm.fallbacks` (`[{provider, model}]` for the configured primary, `[]` when none)

## 4. Chat and reports

- [ ] 4.1 `FALLBACK_REASON_LABELS` in `app/report.py`; report tag and "(respaldo)" provider cell in the comparison
- [ ] 4.2 Chat: metrics summary gains `fallback_from_provider`, `fallback_from_model`, `fallback_reason`; caption under the reply and in the metrics; options caption with the fallback order for the selected provider, or a mention of `LLM_PROVIDERS`

## 5. Tests

- [ ] 5.1 Service: each eligible reason moves on, `rejected` and incomplete answers don't, fallback list for a request on `openai`, all fail (last error, each provider once), ineligible failure on a fallback stops, no list, result fields with attempts; `_fallback_targets` order with a fake third provider; streams: error on open and on first read move on, error after a delta and cancellation don't, deltas from the answering provider
- [ ] 5.2 Cache: fallback answer stored under the answering provider's key only; fallback served from the cache with the `fallback` record
- [ ] 5.3 Logging (order and fields, one `llm_fallback` per move, `fallback_from` null otherwise), API (`fallback` with attempts and OpenAPI, `/health` `llm.fallbacks`), chat (captions, metrics, options per selected provider) and reports (tag, provider cell)
- [ ] 5.4 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`: all pass

## 6. Verification

- [ ] 6.1 Live check (about $0.03): with `LLM_PROVIDERS=anthropic,openai` and an invalid Anthropic key for one run, the API answers from OpenAI with the `fallback` record and the logs show `llm_fallback`; with the valid key, no fallback
- [ ] 6.2 You check: the chat with `LLM_PROVIDERS` set (options caption for each selected provider; an answer from the fallback with its caption and metrics; a downloaded report with the tag and the "(respaldo)" cell), and `/health` showing `llm.fallbacks`

## 7. Documentation

- [ ] 7.1 README (Spanish): configuration table (`LLM_PROVIDERS`), a "Proveedores de respaldo" section (the order and the per-request list, when it moves on and when not, streaming, cache, what is shown, cost), `/health`, logs (`llm_fallback`, `fallback_from`), chat; test count
- [ ] 7.2 CLAUDE.md: configuration variable, the request flow with the fallback loop, session 3 step 7 status
