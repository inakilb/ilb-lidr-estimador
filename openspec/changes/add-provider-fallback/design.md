# Design

## Context

Since `migrate-to-litellm`, every call goes through one seam (`_completion` → `litellm.completion`), wrapped by two functions:

- `_generate(transcription, settings, …)` returns an `EstimationResult`, or raises `LLMUpstreamError` / `IncompleteEstimationError`;
- `_stream(...)` is a generator that yields text deltas and returns the result. It raises from the iteration, and logs `estimation_cancelled` when closed early.

The public entry points do the rest:

1. `_prepare()` validates the input and resolves the request's settings (the effective provider and model, as a `model_copy`).
2. `_plan_cache()` looks the request up in the response cache. Streams do this eagerly.
3. A call is made, or a hit returned.
4. `_store()` writes a fresh result under the request's key.

`default_model(settings, provider)` gives `LLM_MODEL` for the configured provider and the catalog default for any other. `PROVIDERS` lists the registered providers. `LLMUpstreamError` has `retryable` and `status_code`, mapped from LiteLLM's exceptions in `_upstream_error()`. LiteLLM retries transient failures twice (`num_retries=2`) before raising.

Decisions so far:

- **From the 2026-12-04 exploration:**
  - our own loop, not the Router;
  - fall back on 429, 5xx, timeout, connection, quota exhausted and 401, never on 400, refusals or truncations;
  - streams only before the first delta;
  - always visible, also with an explicit `provider`;
  - a fallback answer cached under the key of the provider that answered.
- **From the proposal review (2026-12-05), replacing the single fallback:**
  - an ordered list `LLM_PROVIDERS`;
  - the request's provider removed from it, keeping the order;
  - walk the whole list;
  - each provider with its default model;
  - a listed provider without a key is a configuration error.

## Goals / Non-Goals

**Goals:**

- When a provider fails for a reason another provider can fix, try the other providers in the configured order.
- Deterministic and testable: no load balancing, no state between requests.
- The same accounting, cache and logging as any call, plus a record of the fallback everywhere a result is shown.
- Ready for a third provider: adding Gemini to `PROVIDERS` makes it valid in the list, with no fallback code to change.

**Non-Goals:**

- A model per fallback entry, or a fallback to another model of the same provider.
- Weights, cooldowns or health tracking across requests.
- Splicing streams, or restarting a stream after text was shown.
- A per-request order.
- The LiteLLM Router.

## Decisions

### 1. A `reason` on `LLMUpstreamError`

`_upstream_error()` already decides the message and `retryable` per exception. It now also sets `reason`:

| Failure | `reason` | Move on? |
|---|---|---|
| `Timeout` | `timeout` | yes |
| `APIConnectionError`, transport error partway | `connection` | yes |
| quota exhausted (any status) | `quota_exhausted` | yes |
| 429 | `rate_limited` | yes |
| ≥ 500 (incl. 529) | `server_error` | yes |
| 401, 403 | `auth_error` | yes |
| other 4xx (400, 404, 422…) | `rejected` | no |
| stream ended without usage | `server_error` | yes, but in practice never: it happens after the deltas |

`FALLBACK_REASONS` is a frozenset of the "yes" codes.

- **Why a reason code and not `retryable`:** the two questions differ. "Retry the same provider later" is false for quota and auth errors, yet another provider can answer. A code also gives the logs, the API and the UI one vocabulary.
- **403 counts as 401:** both say "this key can't be used here". 404 (`rejected`) stays out: it usually means a model name the account can't use, which another provider wouldn't fix for the same request.

### 2. The fallback list

```python
def _fallback_targets(configured: Settings, requested: Settings) -> list[Settings]:
    """The request's fallback attempts, in order: LLM_PROVIDERS without the request's provider,
    each with its default model. Empty when LLM_PROVIDERS sets no fallback."""
    return [
        requested.model_copy(
            update={"llm_provider": name, "llm_model": default_model(configured, name)}
        )
        for name in configured.llm_providers
        if name != requested.llm_provider
    ]
```

- **Inputs.** `configured` is the settings as loaded (`settings or get_settings()` in `_prepare`); `requested` is `_prepare()`'s result.
- **The two examples from the review:**

  ```
  LLM_PROVIDERS = [anthropic, openai, gemini]
  requested anthropic → [openai, gemini]
  requested openai    → [anthropic, gemini]      # order kept, primary removed
  ```

- **Removing by provider, not by provider-and-model:** you described the list as providers. A request on Anthropic with `model=claude-haiku-5-5` therefore never falls back to Anthropic's `LLM_MODEL`; it goes to the next provider.
- **The validator guarantees** that every listed provider is registered, unique and has its key. So no key check is needed at call time. `model_copy` keeps every key, and each attempt reads its own through `PROVIDERS[...].key_field`.
- **Empty `LLM_PROVIDERS` means `[]`, no fallback**, so the default behaviour is unchanged. A list with only `LLM_PROVIDER` behaves the same.

### 3. The loop, for both modes

**Generate:**

```python
def generate_estimation(...):
    configured = settings or get_settings()
    requested = _prepare(transcription, configured, provider, model)
    targets = [requested, *_fallback_targets(configured, requested)]
    failed: list[FailedAttempt] = []
    for index, target in enumerate(targets):
        try:
            return _attempt(transcription, target, ..., fallback=_fallback_info(requested, failed))
        except LLMUpstreamError as error:
            failed.append(FailedAttempt(target.llm_provider, target.llm_model, error.reason))
            last = index == len(targets) - 1
            if last or error.reason not in FALLBACK_REASONS:
                raise
            _log_fallback(target, targets[index + 1], error, streamed=False)
```

- **`_attempt(...)`** is today's body of `generate_estimation` after `_prepare`: `_plan_cache`, a hit or `_generate`, then `_store`. It gains a `fallback: FallbackInfo | None` argument, which is `None` on the first attempt and built from `failed` afterwards. It passes `fallback_from` to `_build_result` (logged in `estimation_generated`) and sets `result.fallback`; a hit also gets `fallback`.
- `IncompleteEstimationError` and the other service errors are not `LLMUpstreamError`, so they pass through and stop the loop.
- Every failed call has already logged its own `llm_request_failed`; the loop adds one `llm_fallback` per move.

**Stream:** the same walk, inside one generator. Only failures before the first delta move on:

```python
def _fallback_stream(first: Generator, targets: list[Settings], transcription, ...) -> Generator:
    failed: list[FailedAttempt] = []
    current = first                      # the requested target's stream, built eagerly
    index = 0
    try:
        while True:
            target = targets[index]
            yielded = False
            try:
                while True:
                    delta = next(current)    # StopIteration(result) or LLMUpstreamError
                    yielded = True
                    yield delta
            except StopIteration as stop:
                return stop.value
            except LLMUpstreamError as error:
                failed.append(FailedAttempt(target.llm_provider, target.llm_model, error.reason))
                last = index == len(targets) - 1
                if yielded or last or error.reason not in FALLBACK_REASONS:
                    raise
                _log_fallback(target, targets[index + 1], error, streamed=True)
                current.close()              # the failed stream, before replacing it
                index += 1
                current = _attempt_stream(
                    transcription, targets[index], ..., fallback=_fallback_info(targets[0], failed)
                )
    finally:
        current.close()   # on return, error or the consumer closing: the current stream
```

- `stream_estimation()` keeps its eager checks and eager cache lookup for the requested target. It builds `first` as today (a hit replay, or `_stream_and_store(_stream(...))`) and wraps it in `_fallback_stream` only when the fallback list is not empty.
- **"Before the first delta"** is exact: `yielded` turns true only after a delta has been handed to the consumer. A failure while opening, or on the first read (a provider that reports errors inside the first chunk), is still eligible.
- **Cancellation:** `GeneratorExit` arrives at `yield delta`, skips the `except` clauses, and the outer `finally` closes the current stream, which logs `estimation_cancelled` as today. A closed stream never moves on.
- **Why the `finally` is outside the loop:** a `finally` inside it would run after the `except` block had already replaced `current` with the next provider's stream, and close that new stream before its first read. The first draft of this design had exactly that bug; implementation caught it.
- **Lookups for later attempts** happen inside the generator, when each one starts. A Redis timeout there can delay the first delta by at most 0.5 s per attempt, only on this already-degraded path.

### 4. Cache: lookup and store per attempt

`_attempt` computes its plan from the settings it is given. So each attempt's lookup and store use that attempt's key (provider and model are part of the key), and the requested key is never written with a fallback answer. `use_cache=False` applies to every attempt: no lookup, and the store overwrites the answering attempt's key.

### 5. What a fallback result carries

- **`EstimationResult.fallback: FallbackInfo | None`**, where `FallbackInfo(requested_provider, requested_model, reason, attempts)` is a frozen dataclass.
  - `reason` is the requested target's failure (`attempts[0].reason`).
  - `attempts` is a tuple of `FailedAttempt(provider, model, reason)`, in order.

| Place | What appears |
|---|---|
| **API** | `fallback: {requested_provider, requested_model, reason, attempts: [{provider, model, reason}]}` or `null`, on top of the `provider` / `model` that answered |
| **`/health`** | `llm.fallbacks`: the configured primary's fallback list, `[{provider, model}]`, in order, or `[]` |
| **Logs** | `llm_fallback` per move (WARNING: from, to, reason, `upstream_status`, `streamed`); `estimation_generated.fallback_from` (the requested target) |
| **Chat** | a caption under the reply naming the answering provider, the requested one and the reason (with several failures, all of them in order); the same note in the metrics; the metrics summary gains `fallback_from_provider`, `fallback_from_model` and `fallback_reason`; the options section shows "Respaldo: openai · gpt-4o-mini" (several providers joined by "→") for the selected provider, computed with the same `_fallback_targets`, or mentions `LLM_PROVIDERS` |
| **Reports** | a tag in the single report; "openai (respaldo)" in the comparison's provider cell |

- **Spanish reason labels** are defined once, in `app/report.py` (`FALLBACK_REASON_LABELS`), and used by both the chat and the reports:
  - `rate_limited` → «límite de peticiones»
  - `server_error` → «error del servidor o sobrecarga»
  - `timeout` → «tiempo de espera agotado»
  - `connection` → «error de conexión»
  - `quota_exhausted` → «sin crédito»
  - `auth_error` → «error de autenticación»

### 6. Settings

`llm_providers: Annotated[list[LLMProvider], NoDecode] = []`.

- **Parsing:** a `before` validator splits the comma-separated string and strips spaces, as `cors_allowed_origins` does. An unknown name fails the `LLMProvider` literal, which the error reports as `llm_providers`.
- **Checks** in the existing `_check_provider` model validator, after the primary is resolved:
  - no duplicates;
  - `LLM_PROVIDER` in the list when the list is not empty;
  - every listed provider has its key; the error names `<PROVIDER>_API_KEY`.
- **No value in errors:** errors name fields, never values (`hide_input_in_errors` is already on).
- **Why the primary must be in the list:** otherwise, where the primary sits in the order would be ambiguous. Requiring it also makes the list read as the whole order of preference, primary included.

### 7. `tenacity`, found missing during implementation

LiteLLM's `num_retries` goes through `completion_with_retries`, which imports `tenacity`. LiteLLM 1.111.0 does not declare it, so it was absent, and every provider error became `Exception("tenacity import failed …")` instead of a LiteLLM exception. That's a 500 in the API, and no fallback, since the loop only sees `LLMUpstreamError`.

- **Fix:** `tenacity==9.2.1` as a pinned runtime dependency (released 2026-10-07, past the 7-day cooldown).
- **Regression test:** it monkeypatches the seam to call the **real** `litellm.completion` with `mock_response="litellm.RateLimitError"` and `"litellm.InternalServerError"`, retries included, and expects `LLMUpstreamError` with the matching `reason`. The other tests replace the seam entirely, which is why they missed it.

### 8. `LITELLM_MODE`, also found during implementation

LiteLLM's default `LITELLM_MODE=DEV` loads `.env` into `os.environ` when it is imported. That leaks every `.env` value, API keys included, into the process environment. It leaked a user's `LLM_PROVIDERS=anthropic,openai,gemini` into `make_settings()` calls made while pytest collected the parametrized tests.

- **Fix:** the service sets `LITELLM_MODE=PRODUCTION` (with `setdefault`) before the import, next to `LITELLM_LOCAL_MODEL_COST_MAP`, and so do the test helpers.
- **Regression test:** a fresh interpreter, run in a temporary folder with its own `.env`, imports the service and finds none of that file's values in `os.environ`.

### 9. Tests

- **Service** (`tests/test_llm_service.py`), with both fakes and `LLM_PROVIDERS=anthropic,openai`:
  - every eligible reason moves on; `rejected` and incomplete answers don't;
  - the fallback list for a request on `openai` starts with `anthropic` using `LLM_MODEL`;
  - all providers fail: the last error, each provider called once;
  - an ineligible failure on a fallback stops the walk;
  - with no list, no other call;
  - the result fields, `attempts` included;
  - streams:
    - an error on open, and an error on the first read, both move on;
    - an error after a delta doesn't;
    - a cancelled stream doesn't;
    - the deltas come from the answering provider.
- **`_fallback_targets` order with three providers:** tested with a fake third registration added to `PROVIDERS` in the test, so the review's example is covered before Gemini exists.
- **Cache** (`tests/test_cache.py`): a fallback answer is stored under the answering provider's key only, and a fallback is served from the cache with the `fallback` record.
- **Config** (`tests/test_config.py`): the rules (empty, order with spaces, primary missing, unknown or repeated name, missing key).
- **Logging:** the event order and fields, one `llm_fallback` per move, `fallback_from` null without a fallback.
- **API:** the `fallback` field (`attempts` included), `null` by default, and in OpenAPI; `/health` `llm.fallbacks`.
- **Chat and reports:** the captions, the metrics fields, the options caption per selected provider, the report tag and the provider cell.

## Risks / Trade-offs

- **[A fallback answer differs in style and cost from the requested model]** → It is always labelled, in the API, the chat, the reports and the logs, and the requested key is never filled with it.
- **[Falling back on 401 hides a broken key]** → Each move is logged at WARNING with `reason` `auth_error` on every request, and shown to the user, so a broken key stays visible.
- **[A slow chain: LiteLLM's 2 retries for every failing provider before moving on]** → Accepted. Retries fix most transient errors without switching providers. With N failing providers, the wait grows with N, which is the price of trying them all.
- **[Quota errors are retried by LiteLLM before falling back]** → A few wasted seconds, no cost: a request rejected for quota is not billed.
- **[Every provider down]** → One attempt per provider, then the last error. No loop.
- **[A configuration mistake blocks start-up]** → Only when `LLM_PROVIDERS` is set (an explicit opt-in). The error names the variable to fix, and `/health` reports `degraded` as for any configuration error.
- **[No same-provider model fallback]** → Out of scope by design (the list is of providers). It could come later with `provider:model` entries, without changing the walk.

## Migration Plan

Additive and off by default. To enable it, set `LLM_PROVIDERS=anthropic,openai` in `.env`, with both keys, and restart. Rollback: unset the variable, or revert the commit.

Verification:

1. **Unit tests**, with simulated failures.
2. **Live check:** an invalid Anthropic key for one run, so the 401 makes OpenAI answer in the API and in the chat, plus one normal request to confirm no fallback when the primary is healthy. About $0.03.

## Open Questions

None.
