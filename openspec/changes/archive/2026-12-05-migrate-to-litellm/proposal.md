# Proposal

## Why

The service talks to each provider through its own SDK (`anthropic`, `openai`), with one request builder, one response parser and one error mapping per provider. Every new provider, and every API change in an SDK, means more provider-specific code. The course moves to LiteLLM from its live session 3 on and keeps it through session 16: one `completion()` call for every provider, which later sessions also use for structured outputs (`instructor`). This change moves the service onto LiteLLM **without changing behaviour**, so the next change (`add-provider-fallback`) can add an automatic fallback provider on top of a single call path.

## What Changes

- **One call path.** Both providers go through `litellm.completion()`:
  - the model is named `anthropic/<model>` or `openai/<model>`;
  - the API key comes from the settings on every call, never from the environment;
  - the per-provider request builders, parsers and stream loops become one builder, one usage normaliser and one stream loop;
  - `PROVIDERS` maps each provider name to its LiteLLM prefix and key, instead of to two functions.
- **The same requests as today.**
  - Anthropic: the system prompt as one block with `cache_control` (prompt caching kept), and `output_config.effort` for Haiku 5.5 sent as is.
  - OpenAI: `prompt_cache_key` and `max_completion_tokens`, and `reasoning_effort` for GPT-6 Luna.
  - Both: `max_tokens` 16,000, no sampling parameters, a 60 s timeout and 2 retries on transient errors.
- **The same results.**
  - **Usage:** normalised to today's fields. LiteLLM's `prompt_tokens` includes the cached tokens, so they are subtracted to get `input_tokens`, for both providers.
  - **Cost:** still computed from `app/model_catalog.py`. LiteLLM's cost matches it exactly in the spike, but the catalog stays the single source.
  - **`finish_reason`:** OpenAI-style (`stop`, `length`, `content_filter`), mapped to today's truncated and refused outcomes.
  - **Identifiers:** the model snapshot comes from the response; the provider request ID from LiteLLM's response headers.
- **The same errors.** LiteLLM's exceptions (OpenAI-style classes with `status_code` and `llm_provider`) are mapped onto `LLMUpstreamError`, with the same `retryable` rules, quota detection and messages, and never a key.
- **Streaming** keeps deltas, `first_token_ms`, the final result, `estimation_incomplete`, errors partway and cancellation through `stream.close()`.
  - **The one visible difference:** LiteLLM does not expose the usage Anthropic reports at the start of a stream. So `estimation_cancelled` for a cancelled Anthropic stream now has null token counts and a null `cost_usd_known`, as OpenAI's already has. The exact cost is still in the provider's console, through `provider_request_id`.
- **LiteLLM configured safely:**
  - local price map only (`LITELLM_LOCAL_MODEL_COST_MAP`, no download at import);
  - telemetry off and no debug banner;
  - its logger rendered in the shared log format, at WARNING.
- **Supply-chain hardening.** LiteLLM was compromised on PyPI twice in 2026 (1.82.7 and 1.82.8 in March, 1.107.0 in October).
  - **Pin:** exact (`litellm==1.111.0`, released 25 November 2026 and verified in the spike).
  - **Bad versions:** excluded with a constraint.
  - **Upgrade cooldown:** `exclude-newer-package` holds back LiteLLM releases younger than 7 days.
  - **Hashes:** `requirements.txt` is exported with them, so pip users verify them too.
- **Dependencies.**
  - `anthropic` is removed.
  - `litellm` is added.
  - `openai` stays declared: LiteLLM uses it, and the course setup lists it.
- **Tests.**
  - The fakes switch from SDK clients to a fake `litellm.completion`. The helpers keep their names (`fake_anthropic`, `anthropic_response`, `FakeAnthropicStream`…), so most tests stay as they are.
  - Errors are built as LiteLLM exceptions.
  - New tests for usage normalisation, the request shapes, and the dependency pins.
- **Docs**: README (stack, service, logs, Docker image size) and CLAUDE.md.

Out of scope:

- the fallback provider (next change);
- the LiteLLM Router, proxy, callbacks and its own cache;
- new providers;
- structured outputs (`instructor`).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `llm-estimation-service`:
  - "Provider and model selection": one LiteLLM call path; `PROVIDERS` as name → prefix and key.
  - "Prompt caching" and "OpenAI request": the same request, sent through LiteLLM.
  - "Error handling": LiteLLM's exceptions, LiteLLM's retries.
  - "Streaming estimation": a LiteLLM stream, and no early usage on cancel.
  - New "LiteLLM gateway": call settings, usage normalisation, `finish_reason` mapping, safe configuration.
- `structured-logging`:
  - "Structured log events": `estimation_cancelled` has null token counts for both providers;
  - "One format for all loggers": the LiteLLM logger replaces the SDK loggers.
- `project-structure`: "Declared dependencies": `litellm` pinned exactly with a cooldown and the bad versions excluded; `anthropic` removed; `requirements.txt` with hashes.

## Impact

- Changed:
  - `app/services/llm_service.py`, `app/logging_config.py`;
  - `pyproject.toml`, `uv.lock`, `requirements.txt`, `.github/workflows/ci.yml` (export check with hashes);
  - `tests/helpers.py`, `tests/conftest.py`, and the tests that build provider responses or errors (`test_llm_service.py`, `test_logging.py`, `test_streamlit_app.py`, `test_cache.py`, `test_structure.py`, `test_ci_workflow.py` if needed);
  - README.md, CLAUDE.md.
- **API, chat, cache and reports: no change.** The same requests, results, statuses and messages.
- **Docker:** the API image grows from about 229 MB to 669 MB (measured; LiteLLM and its dependencies are about 307 MB installed). No Dockerfile change.
- **Cost:** none. The same requests and the same prompt caching. Verification needs a few real calls (about $0.05).
