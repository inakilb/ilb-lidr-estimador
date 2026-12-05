# Design

## Context

`app/services/llm_service.py` has one code path per provider:

- **Anthropic:** `_anthropic_request`, `_anthropic_outcome`, `_anthropic_input_usage`, `_generate_with_anthropic` and `_stream_with_anthropic`, using `messages.create()` and `messages.stream()`.
- **OpenAI:** `_openai_request`, `_openai_outcome`, `_generate_with_openai` and `_stream_with_openai`, using Chat Completions with `stream=True` and `include_usage`.
- **Error mapping:** one `_upstream_error(e, sdk)` for both SDK exception hierarchies, plus `httpx2.TransportError` for streams cut partway.

Above that layer, everything is provider-neutral: `_build_result`, the response cache, the API, the chat and the reports. `PROVIDERS` maps each name to `Provider(generate, stream)`.

The exploration on 2026-12-04 decided LiteLLM (the course's choice, kept through session 16), split into this change, with no behaviour change, and `add-provider-fallback`. A spike with LiteLLM 1.111.0 and real calls established:

- **Anthropic `cache_control`:** passed through. Cache write and read counts are reported, in streaming too.
- **`prompt_tokens`:** includes the cache tokens (6,795 = 59 + 6,736) for both providers.
- **Haiku 5.5:** `output_config: {effort: low}` is passed as is. `reasoning_effort` would be rewritten into adaptive thinking plus effort, which is a different request.
- **OpenAI:** `prompt_cache_key` passes through, and cached tokens are reported, streaming included.
- **GPT-6 Luna:** `reasoning_effort` passes through.
- **Identifiers:** `response.model` is the snapshot (`claude-haiku-4-5-20251001`). The provider request ID is in `_hidden_params["additional_headers"]["llm_provider-request-id"]`, for streams too. Stream chunk IDs are synthetic (`chatcmpl-…`).
- **`finish_reason`:** OpenAI-style (`length` for `max_tokens`).
- **Streams:** `stream.close()` works. No usage is exposed before the end of a stream.
- **Exceptions:** OpenAI-style classes with `status_code` and `llm_provider`: `AuthenticationError` 401, `NotFoundError` 404, `Timeout` 408, `RateLimitError` 429, `InternalServerError` 500. `mock_response="litellm.<Error>"` raises them without a network call.
- **Price map:** LiteLLM's local map has all four models, and its computed cost equals the catalog's.
- **Footprint:** LiteLLM and its dependencies take about 307 MB (`litellm` itself 175 MB).

## Goals / Non-Goals

**Goals:**

- One call path for both providers, with the same requests, results, errors, logs and caching as today.
- A single seam that the next change can wrap in a fallback loop, and that tests can replace.
- Supply-chain hardening for a dependency that was compromised twice in 2026.
- Test churn kept low: same helper names, same assertions where behaviour is unchanged.

**Non-Goals:**

- The fallback itself (next change).
- The LiteLLM Router, proxy, callbacks, its response cache, or its cost calculation.
- New providers or models.
- `instructor` and structured outputs.
- Shrinking LiteLLM's footprint (for example a slimmer install). Accepted as the cost of the choice.

## Decisions

### 1. One seam: `_completion(**kwargs)`

```python
def _completion(**kwargs: Any) -> Any:
    """The only place that calls LiteLLM (tests replace it)."""
    return litellm.completion(**kwargs)
```

- **`_call_kwargs(settings, transcription, use_examples, *, stream)`** builds the full call: `model`, `api_key`, `messages`, the token limit, `timeout=60`, `num_retries=2`, the provider's cache settings, the catalog's per-model options, and, when streaming, `stream=True` with `stream_options={"include_usage": True}`.
- **The per-provider differences are data, not code:**

  | | Anthropic | OpenAI |
  |---|---|---|
  | System message | one text block with `cache_control: {"type": "ephemeral"}` | a plain string |
  | Token limit | `max_tokens=16000` | `max_completion_tokens=16000` |
  | Cache key | none | `prompt_cache_key` per prompt variant |
  | Per-model options | from the catalog: Haiku 5.5 `output_config` | from the catalog: GPT-6 Luna `reasoning_effort` |

- **`PROVIDERS`** becomes `{"anthropic": ProviderInfo(prefix="anthropic", key_field="anthropic_api_key"), "openai": ProviderInfo(prefix="openai", key_field="openai_api_key")}`, and `_has_api_key` reads `key_field`. Adding Gemini later means a catalog entry plus one registration.
- **Why one seam:**
  - The next change wraps it: try the primary, then the fallback.
  - Tests patch one function instead of two SDK clients.
  - Calling `litellm.completion` directly is also what `instructor.from_litellm` wraps in later sessions, so structured outputs would reuse the same path.
- **Rejected: the LiteLLM Router.**
  - It load-balances between deployments, which the course itself got wrong.
  - It keeps per-process state that the API and the chat would not share.
  - It is not needed for a single call.

### 2. Normalising the response

`_outcome(finish_reason, text, refusal, usage)` returns `(incomplete, tokens)` for both providers and both modes.

- **Tokens:**
  - `cache_read` = `usage.cache_read_input_tokens`, or `usage.prompt_tokens_details.cached_tokens`, or 0;
  - `cache_write` = `usage.cache_creation_input_tokens`, or `usage.prompt_tokens_details.cache_write_tokens`, or 0;
  - `input_tokens` = `prompt_tokens - cache_read - cache_write`. The spike showed `prompt_tokens` includes both, for Anthropic and OpenAI alike (GPT-6 Luna reports cache writes too);
  - `output_tokens` = `completion_tokens`.
- **Outcome:**
  - `length` → truncated;
  - `content_filter`, or refusal text (`message.refusal` or `delta.refusal` when LiteLLM provides it) → refused;
  - empty text → empty (the existing check in `_build_result`).

  Anthropic's refusal category (`stop_details.category`) is no longer available, so the refused message becomes generic. That is the only wording change, and only in a log and error message.
- **Text:** `choice.message.content`, which never includes thinking. LiteLLM puts thinking in `reasoning_content`, which is ignored.
- **`CallInfo`:**
  - `model_snapshot` from `response.model` (for streams, from the chunks, which carry the requested name: `claude-haiku-4-5` rather than `claude-haiku-4-5-20251001`; verified live);
  - `provider_request_id` from `_hidden_params["additional_headers"]["llm_provider-request-id"]`, else `response.id`;
  - `stop_reason` = the normalised `finish_reason`.
- **Cost:** stays `estimate_cost_usd()` from the catalog. LiteLLM's `response_cost` is ignored, so the catalog stays the single source of prices.

### 3. Streaming

`_stream(...)` is one generator for both providers:

1. Open: `stream = _completion(**kwargs, stream=True)`. Errors here are mapped as for `generate`.
2. Iterate the chunks:
   - record the snapshot (`chunk.model`) and the request ID (from the stream's hidden params);
   - yield `delta.content`, recording `first_token_ms` and the characters received;
   - collect refusal text without yielding it;
   - remember `finish_reason` and the last `usage`.
3. On `GeneratorExit`: `stream.close()`, then `_log_cancelled(..., input_usage=None)`.
4. On a LiteLLM exception, or an `httpx` / `httpx2` transport error partway: `_upstream_failure(...)`.
5. No usage chunk → a retryable `LLMUpstreamError("The stream ended without usage.")`, exactly as OpenAI streams today.
6. Build the result with `_outcome` and `_build_result`, as for `generate`.

- **The one behaviour change:** cancelled Anthropic streams lose their input-side usage. LiteLLM's wrapper keeps partial usage internally (`_record_partial_usage_for_failure`), but it is private API. Depending on it would break silently on any upgrade. So `estimation_cancelled` reports null counts for both providers, and `_anthropic_input_usage` is deleted. The cost of a cancelled call remains findable through `provider_request_id`.

### 4. Errors

`_upstream_error(e)` maps LiteLLM's exceptions, most specific first:

| LiteLLM exception | `LLMUpstreamError` | `retryable` |
|---|---|---|
| `Timeout` | "timed out" | true |
| `APIConnectionError` | "could not connect" | true |
| any status, quota exhausted (detected as today) | "no credits" | false |
| `RateLimitError` | "rate limited" | true |
| `status_code` ≥ 500 (`InternalServerError`, `ServiceUnavailableError`, 529 overloaded) | "server error or overloaded" | true |
| `AuthenticationError` | "invalid API key" | false |
| `PermissionDeniedError` | "permission denied" | false |
| `NotFoundError` | "model not found" | false |
| other `APIStatusError` / `BadRequestError` | "request rejected" | false |

- **Quota detection** keeps the existing logic: OpenAI's code `insufficient_quota`, or "credit balance" in Anthropic's message. LiteLLM's message embeds the provider's error body, so the substring checks still apply. A test covers both.
- **Mid-stream transport errors:** `httpx.TransportError` (LiteLLM's HTTP client) and `httpx2.TransportError` (the `openai` SDK's) are mapped to "connection lost", retryable.
- **`retry_after`:** read from the exception's response headers when LiteLLM provides them (`e.response.headers` or `e.litellm_response_headers`). Otherwise it is null. The logging spec now says "when LiteLLM exposes the header".
- **Retries:** `num_retries=2` asks LiteLLM to retry transient failures, as the SDKs' default `max_retries=2` did. The SDK retry log lines (`anthropic._base_client` at INFO) disappear. LiteLLM's own retry messages go to its logger, which stays at WARNING. That's acceptable: the final failure is still logged once as `llm_request_failed`.

### 5. LiteLLM configuration and logging

- **At import, before `import litellm`:** `os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")`. LiteLLM reads it at import to skip downloading its price map from GitHub.
- **After the import:**
  - `litellm.suppress_debug_info = True`;
  - `litellm.telemetry = False`;
  - `litellm.drop_params = False`, the default: an unsupported parameter fails loudly instead of being dropped silently.
- **No callbacks** are registered: no success or failure loggers, no LiteLLM logging of the requests.
- **Logging (`app/logging_config.py`):**
  - `RETRY_LOGGERS` (`anthropic._base_client`, `openai._base_client`) is removed;
  - the `LiteLLM`, `LiteLLM Router` and `LiteLLM Proxy` loggers are set to WARNING;
  - all loggers keep going through the shared structlog formatter. LiteLLM attaches its own handler at import, so `configure_logging` removes the handlers of LiteLLM's loggers and lets them propagate. The logging tests check this.

### 6. Supply chain

In `pyproject.toml`:

```toml
dependencies = [..., "litellm==1.111.0", "openai>=3.57.0", ...]   # anthropic removed

[tool.uv]
# LiteLLM was published compromised on PyPI in 2026 (1.82.7, 1.82.8 in March; 1.107.0 in
# October). Never resolve those, and never pick a release younger than 7 days: both
# compromises were caught within hours.
constraint-dependencies = ["litellm!=1.82.7,!=1.82.8,!=1.107.0"]
exclude-newer-package = { litellm = "7 days" }
```

- **The exact pin** is the main protection: `uv sync --locked` installs only `1.111.0`, verified by the hashes in `uv.lock`.
- **The constraint and the cooldown** protect the upgrade path (`uv lock --upgrade-package litellm`), which is where a malicious release would get in.
- **To verify during implementation:** that a relative `exclude-newer-package` does not make `uv lock --check` / `--locked` fail as days pass. If it does, use a fixed date that is updated on each upgrade, and document it.
- **`requirements.txt` with hashes.** The export command drops `--no-hashes`, so pip users verify packages as `uv` does. This changes three places: the CI check in `.github/workflows/ci.yml` (and its test, if it asserts the command), CLAUDE.md and the README.
- **Why 1.111.0:** it's the newest mainline release older than 7 days on 4 December 2026, and the spike ran on it.
- **Rejected: taking the latest (1.112.1).** It is two days old, inside the cooldown window.

### 7. Tests: the same helper API, LiteLLM shapes

- **`tests/helpers.py`:**
  - `FakeLLMClient` becomes `FakeCompletion`: it records each call's kwargs and returns or raises `result`;
  - `anthropic_response(...)` and `openai_response(...)` keep their signatures and return `litellm.ModelResponse` objects, with `prompt_tokens` including the cache tokens as LiteLLM reports them, `finish_reason` mapped (`end_turn` → `stop`, `max_tokens` → `length`, `refusal` → `content_filter`) and `_hidden_params` carrying a request ID;
  - `FakeAnthropicStream` and `openai_chunks` / `FakeOpenAIStream` produce LiteLLM-style chunks (`ModelResponseStream`) with `close()` and `closed`;
  - `status_error(cls, code, ...)` builds LiteLLM exceptions.
- **`conftest.py`:** the `fake_anthropic` and `fake_openai` fixtures both patch `llm_service._completion`, and dispatch on the model prefix, so a test that uses both still works.
- **Assertions about the request** (`call["system"][0]["text"]`, `call["model"]`…) change to the LiteLLM call shape: `call["messages"][0]["content"][0]["text"]`, and `call["model"] == "anthropic/claude-haiku-4-5"`. These are the bulk of the edits. The behaviour assertions (results, logs, errors, cache, chat) stay.
- **New tests:**
  - usage normalisation (Anthropic and OpenAI, cache read and write);
  - the request shape per provider (cache marker, `prompt_cache_key`, the limit field, catalog options, no sampling parameters);
  - LiteLLM configured without a remote price map;
  - `pyproject.toml` pins (exact version, constraint, cooldown, no `anthropic`);
  - `requirements.txt` with hashes.

## Risks / Trade-offs

- **[A future malicious LiteLLM release]** → An exact pin with lock hashes, the bad versions excluded, a 7-day cooldown before any upgrade, and hashes for pip users. LiteLLM still runs with the API keys in the process, as any provider client would. Rotate keys if a compromise is ever reported for the pinned version.
- **[LiteLLM lags behind a provider parameter (the opposite of the independence wanted)]** → `drop_params=False` makes a dropped parameter fail loudly. The request-shape tests and the live check catch a regression on upgrade.
- **[The image almost triples (from about 229 MB to 669 MB, measured)]** → Accepted. The README states the new size. No functional impact.
- **[Cancelled Anthropic streams lose their input usage in the logs]** → Documented spec change. The provider console still has the exact cost, through `provider_request_id`.
- **[LiteLLM changes its usage or `finish_reason` mapping in a later version]** → The normalisation is covered by tests built on LiteLLM's own types, and the live check verifies it end to end. Upgrades are deliberate (exact pin).
- **[Retry log lines disappear]** → The final failure is still logged once. The retry count is unchanged (2).
- **[LiteLLM's import is slower and heavier]** → A one-off cost at start-up (uvicorn, Streamlit), measured during implementation. The tests import it once.

## Migration Plan

1. `uv remove anthropic`; `uv add "litellm==1.111.0"`; add the constraint and the cooldown; re-lock; export `requirements.txt` with hashes; update the CI check.
2. Replace the provider layer as above; adapt the helpers and tests; add the new tests.
3. Live check with your keys:
   - an Anthropic generate and stream (prompt cache write then read);
   - an OpenAI generate and stream;
   - Haiku 5.5 and GPT-6 Luna once each;
   - a cancelled stream in the chat;
   - compare usage and cost with the logs before the change.
4. Build the Docker image and record its size.

Rollback: revert the commit and run `uv sync`. Nothing persistent changes, and the response cache keys are unaffected (the key does not depend on the client library).

## Open Questions

None. The relative cooldown with `--locked` is verified in task 1.3.
