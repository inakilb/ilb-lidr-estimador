# Proposal

## Why

When the configured provider is overloaded, rate-limited, out of credit, or rejects its key, every estimation fails, in the API and in the chat, even if another provider's key is in `.env` and would answer. The course's live session adds a fallback provider, but its LiteLLM Router shuffles calls between the two models instead of falling back, and from session 4 it skips the fallback for streams. With all calls now going through one LiteLLM call path (`migrate-to-litellm`), this change adds a real, opt-in fallback that is always visible, so a degraded answer is never mistaken for the requested one.

## What Changes

- **An ordered list of providers**, off by default.
  - `LLM_PROVIDERS` holds the providers in order, comma-separated, for example `LLM_PROVIDERS=anthropic,openai` (later `anthropic,openai,gemini`).
  - Empty means only `LLM_PROVIDER`, with no fallback.
  - `LLM_PROVIDER` stays the primary and must be in the list.
  - Every listed provider must be registered, listed once, and have its API key set; otherwise it is a configuration error that names the variable, never a value.
  - Each provider uses its default model: `LLM_MODEL` for the configured provider, the catalog default for the others.
- **A fallback list per request.** The request's provider is the one it uses (`LLM_PROVIDER`, or the request's `provider`). Its fallback list is `LLM_PROVIDERS` with that provider removed, **keeping the configured order**:

  ```
  LLM_PROVIDERS = anthropic, openai, gemini
  request on anthropic → fallbacks: openai, gemini
  request on openai    → fallbacks: anthropic, gemini
  ```

  This also covers a request that picks another provider: the list still gives it every other provider, in order.
- **When it falls back.** After LiteLLM's own retries, the service moves to the next provider in the fallback list when the current one fails with one of these reasons:
  - **rate limited** (429);
  - **server error or overloaded** (5xx, 529);
  - **timeout**;
  - **connection error**;
  - **no credits** (quota exhausted);
  - **authentication error** (401 or 403).

  It walks the whole list until one provider answers. It stops at the first failure that is not one of those reasons (other rejected requests such as 400, 404 or 422, or a truncated, refused or empty answer), and when the list runs out. In both cases it reports the last error.
- **Streaming:** it falls back only before the first text delta. After text has been shown, the failure is reported as today (partial text discarded), because two estimations cannot be spliced.
- **Always visible.**
  - The result reports the provider and model **that answered**, plus `fallback`: the requested provider and model, the first failure's reason, and every failed attempt in order.
  - The API returns `fallback` (null when not used).
  - `/health` shows the configured fallback list.
  - The chat shows a note under the answer and in the metrics, and the options section shows the fallback order for the selected provider.
  - The reports mark the estimation.
  - The logs record one `llm_fallback` event per move to the next provider, and `estimation_generated` gains `fallback_from`.
- **Response cache:** every attempt goes through the cache like any call. It looks up its own key and, after a call, stores under the key of the provider and model that answered, never under the requested one. So the next request tries the requested provider again.
- **Implementation:**
  - a small loop over the attempts, around the existing `_generate` / `_stream` calls, not the LiteLLM Router;
  - `LLMUpstreamError` gains a `reason` code that the loop uses to decide.
- **Bug fix found during implementation:** `tenacity==9.2.1` becomes a pinned runtime dependency.
  - LiteLLM's retries (`num_retries=2`, since `migrate-to-litellm`) need it, but LiteLLM 1.111.0 does not declare it. So every provider error became a generic `Exception` (a 500 in the API) instead of `LLMUpstreamError`.
  - The fallback depends on those errors, and the live check exposed it.
  - A regression test now runs simulated errors through the real `litellm.completion`.
- **Second fix found during implementation:** `LITELLM_MODE=PRODUCTION` is set before LiteLLM is imported (service and test helpers).
  - In its default `DEV` mode, LiteLLM loads `.env` into `os.environ` at import, API keys included.
  - That contradicts reading `.env` only through `app.config`, and it leaked a `.env` value into the test collection.
  - Covered by a regression test that imports the service in a fresh interpreter next to a `.env`.
- **Docs and configuration files:**
  - `.env.example`, README (configuration, fallback section, chat, logs), CLAUDE.md;
  - Compose needs no change: it reads `.env`.

Out of scope:

- a different model per fallback provider (each uses its default), or a fallback to another model of the same provider;
- the Router's load balancing and cooldowns;
- falling back after part of a stream;
- choosing the order per request;
- Gemini itself: the list accepts any registered provider, and Gemini will join it when it is registered.

## Capabilities

### New Capabilities

- `provider-fallback`:
  - the fallback list (ordered, without the request's provider);
  - the eligible failure reasons;
  - walking the list;
  - streaming before the first delta;
  - fallback answers in the response cache;
  - visibility in the result.

### Modified Capabilities

- `llm-estimation-service`: "Estimation result" gains `fallback`.
- `estimate-endpoint`: "Response schema" gains `fallback`.
- `fastapi-app`: "Health endpoint" shows the configured fallback list under `llm`.
- `app-config`: new requirement "Provider order".
- `structured-logging`: new requirement "Fallback events".
- `streamlit-chat`: new requirement "Fallback shown in the chat".
- `estimation-report`: new requirement "Fallback in reports".

## Impact

- Changed:
  - `app/config.py`, `app/services/llm_service.py`, `app/schemas/estimation.py`, `app/main.py`;
  - `streamlit_app.py`, `app/report.py`;
  - `.env.example`, `pyproject.toml`, `uv.lock`, `requirements.txt` (`tenacity`);
  - tests for each touched module;
  - README.md, CLAUDE.md.
- **API:** two additive response fields (`fallback` in the estimation response, `llm.fallbacks` in `/health`). No request change.
- **No behaviour change unless `LLM_PROVIDERS` lists more than one provider.**
- **Cost:** a fallback is another paid call, made only when the previous one failed. Verification needs a few real calls (about $0.03).
