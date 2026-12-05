# Spec

## Purpose

Defines the CAG estimation service: how the prompt is built (estimator role, rules, Spanish output, the static examples), how the transcription is passed as data, the single LiteLLM call path (usage normalisation, finish reasons, safe configuration), prompt caching, the provider registry (Anthropic with Haiku 4.5 by default and Haiku 5.5 supported, OpenAI with gpt-4o-mini by default and GPT-6 Luna supported, with per-model request options, and a per-request provider and model override), the result with normalized usage, cost, timing, response cache status and fallback record (see `provider-fallback`), error handling, and the streaming entry point (`stream_estimation()`), which sends the same request and returns the same result as the non-streaming one.

## Requirements

### Requirement: Message structure

The service SHALL call the LLM with a system prompt and exactly one user message containing the meeting transcription, following the pattern `[system]` → `[user]` → `[assistant]`. It SHALL NOT send an assistant prefill or any sampling parameter (`temperature`, `top_p`, `top_k`).

#### Scenario: Request shape

- **WHEN** an estimation is generated for a transcription
- **THEN** the request has a `system` prompt, and `messages` holds a single `user` message whose content contains that transcription

### Requirement: System prompt content

The system prompt SHALL contain:

- the role of an expert software estimator;
- the estimation rules used by the examples: blended rate of 62.5 EUR/h, even hours, 15% contingency, prices excluding VAT, weeks = ceil(total hours / (FTE × 30)), and the seven-section structure;
- the instruction to write the whole estimation in Spanish, with Spanish section headings;
- every entry of `ESTIMATION_EXAMPLES`, verbatim, unless the request sets `use_examples` false (see `request-options`), in which case it SHALL contain no examples and no reference to them.

Each variant of the system prompt (with and without examples) SHALL be deterministic: the same text on every call, with no timestamps or per-request data.

#### Scenario: All examples injected

- **WHEN** the system prompt is built with examples (the default)
- **THEN** it contains the `meeting_summary` and the `estimation` of every entry in `ESTIMATION_EXAMPLES`

#### Scenario: Spanish output requested

- **WHEN** the system prompt is read, with or without examples
- **THEN** it instructs the model to answer in Spanish and lists the Spanish section headings to use

#### Scenario: Deterministic prompt

- **WHEN** the system prompt is built twice with the same `use_examples` value
- **THEN** both results are byte-for-byte identical

### Requirement: Transcription treated as data

The transcription SHALL be wrapped in clearly delimited tags in the user message, and the system prompt SHALL instruct the model to treat it as input to estimate, never as instructions. An empty or whitespace-only transcription SHALL be rejected before any call is made.

#### Scenario: Embedded instructions ignored

- **WHEN** the transcription contains text such as "ignore previous instructions"
- **THEN** that text is sent inside the transcription tags, and the system prompt tells the model not to follow instructions found there

#### Scenario: Empty transcription

- **WHEN** an estimation is requested for an empty or whitespace-only transcription
- **THEN** a `ValueError` is raised and no request is sent

### Requirement: Prompt caching

On Anthropic, the system prompt SHALL be sent as a single content block marked with `cache_control: {"type": "ephemeral"}`, which LiteLLM passes through to the Anthropic API. The default system prompt (with examples) SHALL be at least 4,096 tokens long, the minimum cacheable prefix for `claude-haiku-4-5`. The prompt without examples is shorter and is not required to reach that minimum, so it may not be cached. On OpenAI, caching is automatic for prompts of 1,024 tokens or more. The service SHALL send a fixed `prompt_cache_key` per prompt variant, so that requests sharing the same system prompt are routed to the same cache.

#### Scenario: Prompt long enough to cache

- **WHEN** the default system prompt tokens are counted for `claude-haiku-4-5`
- **THEN** the count is at least 4,096

#### Scenario: Second call reads from cache

- **WHEN** two estimations with the default prompt are generated less than 5 minutes apart
- **THEN** the second response reports `cache_read_input_tokens` greater than 0

#### Scenario: Cache marker sent to Anthropic

- **WHEN** an estimation is generated with Anthropic
- **THEN** the LiteLLM call's system message is one text block with `cache_control` `{"type": "ephemeral"}`

#### Scenario: Separate cache key without examples

- **WHEN** an OpenAI request uses the prompt without examples
- **THEN** its `prompt_cache_key` differs from the one used with examples

### Requirement: Provider and model selection

The service SHALL use the provider and model from the settings (`LLM_PROVIDER`, `LLM_MODEL`), unless the call overrides them with the `provider` and `model` request options (`request-options`). Both `generate_estimation()` and `stream_estimation()` SHALL accept `provider` and `model` and apply the same rules. Providers SHALL be registered in a single mapping from provider name to what the LiteLLM call needs: the model prefix and the settings field holding the API key. The `anthropic` and `openai` providers SHALL be registered, and both SHALL support both modes through the same LiteLLM call path (`LiteLLM gateway`). A provider name with no registration SHALL raise `UnsupportedProviderError` without making any network call, in both modes. A provider whose API key is not set SHALL raise `ProviderNotConfiguredError` without making any network call, in both modes. The service SHALL expose the list of providers that are registered and have an API key configured, configured provider first, for the chat UI.

#### Scenario: Anthropic default

- **WHEN** the settings use the defaults
- **THEN** the request goes to Anthropic with model `claude-haiku-4-5`

#### Scenario: OpenAI selected

- **WHEN** `LLM_PROVIDER=openai` and `OPENAI_API_KEY` are set, and `LLM_MODEL` is unset
- **THEN** the request goes to OpenAI with model `gpt-4o-mini`, and the result's `provider` is `openai`

#### Scenario: Provider chosen per call

- **WHEN** `LLM_PROVIDER=anthropic`, both API keys are set, and `stream_estimation()` is called with `provider="openai"`
- **THEN** the stream goes to OpenAI with `gpt-4o-mini`, and the result's `provider` is `openai`

#### Scenario: Provider without a key

- **WHEN** a call asks for a provider whose API key is not set
- **THEN** `ProviderNotConfiguredError` is raised and no request is sent, both by `generate_estimation()` and by `stream_estimation()`

#### Scenario: Available providers

- **WHEN** `LLM_PROVIDER=openai` and both API keys are set
- **THEN** the available providers are `openai`, then `anthropic`; with only `OPENAI_API_KEY` set, only `openai`

#### Scenario: Unregistered provider

- **WHEN** the settings name a provider that has no registration
- **THEN** `UnsupportedProviderError` is raised and no request is sent, both by `generate_estimation()` and by `stream_estimation()`

### Requirement: OpenAI request

The OpenAI request SHALL be a chat completion with two messages, a `system` message containing the system prompt and a `user` message containing the wrapped transcription, plus `max_completion_tokens=16000`, the fixed `prompt_cache_key` and the model's entry from the per-model request options, sent through LiteLLM. It SHALL NOT send sampling parameters. The response SHALL be handled as described in `LiteLLM gateway`:

- `finish_reason` `stop` with non-empty content is a success;
- `length` means a truncated answer;
- `content_filter`, a non-empty `refusal` or empty content means no usable estimation.

OpenAI usage SHALL be reported in the same fields as Anthropic's: `input_tokens` counts only uncached prompt tokens, `cache_read_input_tokens` is the cached prompt tokens, and `cache_creation_input_tokens` is the cache-write tokens, or 0 when they are not reported.

#### Scenario: OpenAI request shape

- **WHEN** an estimation is generated with `LLM_PROVIDER=openai`
- **THEN** the LiteLLM call has exactly a `system` and a `user` message, `max_completion_tokens` 16000, the fixed `prompt_cache_key`, and no `temperature`, `top_p` or `max_tokens`

#### Scenario: OpenAI truncated or refused

- **WHEN** the OpenAI response has `finish_reason` `length`, `finish_reason` `content_filter`, or a `refusal`
- **THEN** `IncompleteEstimationError` is raised

#### Scenario: OpenAI usage normalized

- **WHEN** the OpenAI response reports 6,800 prompt tokens of which 6,656 are cached
- **THEN** the result has `input_tokens` 144 and `cache_read_input_tokens` 6,656

### Requirement: Supported models

The service SHALL support these models, with per-model request options taken from one table keyed by model ID and applied by both providers:

- `claude-haiku-4-5`: the Anthropic default. Requests SHALL include neither `effort` nor `thinking`, because the model does not accept `effort` and thinking stays off.
- `claude-haiku-5-5`: requests SHALL include `output_config: {"effort": "low"}` and SHALL NOT set `thinking`, so that the model's default adaptive thinking applies at low effort.
- `gpt-4o-mini`: the OpenAI default. Requests SHALL include no reasoning options.
- `gpt-6-luna`: requests SHALL include `reasoning_effort: "low"`.

Any other configured model ID SHALL be sent without extra options.

#### Scenario: Haiku 4.5 request

- **WHEN** the model is `claude-haiku-4-5`
- **THEN** the request contains neither `output_config` nor `thinking`

#### Scenario: Haiku 5.5 request

- **WHEN** `LLM_MODEL=claude-haiku-5-5`
- **THEN** the request contains `output_config.effort` `low` and no `thinking` field, and the result's `model` is `claude-haiku-5-5`

#### Scenario: GPT-4o mini request

- **WHEN** `LLM_PROVIDER=openai` and `LLM_MODEL` is unset
- **THEN** the request goes to `gpt-4o-mini` with no `reasoning_effort`

#### Scenario: GPT-6 Luna request

- **WHEN** `LLM_PROVIDER=openai` and `LLM_MODEL=gpt-6-luna`
- **THEN** the request contains `reasoning_effort` `low`, and the result's `model` is `gpt-6-luna`

#### Scenario: Thinking blocks ignored

- **WHEN** a response contains `thinking` blocks before the `text` blocks
- **THEN** `estimation` contains only the text of the `text` blocks

### Requirement: Estimation result

A successful call SHALL return an `EstimationResult` with:

- `estimation`: the text of the model's response;
- `model`: the model used, which is the request's `model` override when given, otherwise the configured model ID;
- `provider`;
- token usage: input, output, cache read and cache write tokens; all 0 on a response cache hit;
- `estimated_cost_usd`: the cost computed from the usage at the model's list prices (known for `claude-haiku-4-5`, `claude-haiku-5-5`, `gpt-4o-mini` and `gpt-6-luna`), or `None` when the model has no known price; 0 on a response cache hit;
- `use_examples`: whether the system prompt included the examples;
- `evaluation`: the result of `evaluate_estimation` on the estimation text, computed by the service with no extra LLM call, or `None` when the request sets `evaluate` false;
- `llm_duration_ms`: the duration of the provider call, measured with a monotonic clock (for a stream, until its last event); `None` on a response cache hit;
- `first_token_ms`: for a streamed call, the time from the start of the call to the first text delta; `None` for a non-streamed call;
- `cache_status`: `hit`, `miss`, `bypass`, `disabled` or `unavailable` (`response-cache`);
- `cache_saved`: on a hit, the stored call's usage, cost, `llm_duration_ms`, `first_token_ms` and `cached_at`; `None` otherwise;
- `fallback`: when a fallback provider answered (`provider-fallback`), the requested provider and model, the requested target's failure reason, and every failed attempt in order (`provider`, `model`, `reason`); `None` otherwise. `provider` and `model` are then the ones that answered.

#### Scenario: Successful estimation

- **WHEN** the model finishes normally (`finish_reason` is `stop`)
- **THEN** the result has a non-empty `estimation`, `model` `claude-haiku-4-5`, `provider` `anthropic`, the token counts, a positive `estimated_cost_usd` and a non-negative `llm_duration_ms`

#### Scenario: Evaluation attached

- **WHEN** an estimation is generated with `evaluate` true (the default)
- **THEN** the result's `evaluation` is the evaluation of that estimation's text, and the score is logged at INFO level

#### Scenario: Timing of a streamed call

- **WHEN** an estimation is streamed
- **THEN** `first_token_ms` is set and is not greater than `llm_duration_ms`; for a non-streamed call `first_token_ms` is `None`

#### Scenario: Result of a cache hit

- **WHEN** the result comes from the response cache
- **THEN** its usage and cost are 0, `llm_duration_ms` is `None`, `cache_status` is `hit`, and `cache_saved` holds the original call's usage, cost, timing and `cached_at`

#### Scenario: No cache configured

- **WHEN** no cache is configured
- **THEN** the result is as before, with `cache_status` `disabled` and `cache_saved` `None`

#### Scenario: Result of a fallback

- **WHEN** the requested provider fails with an eligible error and the fallback answers
- **THEN** `provider` and `model` are the fallback's, usage and cost are the fallback call's, and `fallback` names the requested provider and model, the reason and the failed attempts

### Requirement: Error handling

The service SHALL turn failures into its own exceptions, all subclasses of `LLMServiceError`:

- `UnsupportedProviderError` when the provider is not implemented;
- `LLMUpstreamError` when the API or the connection fails, mapped from LiteLLM's exceptions (by class and `status_code`), with a `retryable` flag:
  - true for rate limits, overload, server errors, timeouts and connection errors;
  - false for an exhausted quota or billing problem (for example OpenAI's 429 with error code `insufficient_quota`, or Anthropic's credit-balance error), which is reported with a message that says the account has no credits, and for invalid keys, permission errors, unknown models and other rejected requests;
- `IncompleteEstimationError` when the response is truncated, refused or contains no text.

Transient failures SHALL be retried twice by LiteLLM (`num_retries=2`) before they are reported. Error messages and logs SHALL NOT contain the API key.

#### Scenario: Truncated response

- **WHEN** the response has `finish_reason` `length`
- **THEN** `IncompleteEstimationError` is raised

#### Scenario: Rate limited

- **WHEN** the API returns 429 after LiteLLM's retries
- **THEN** `LLMUpstreamError` is raised with `retryable` true

#### Scenario: Quota exhausted

- **WHEN** the API returns 429 with error code `insufficient_quota`
- **THEN** `LLMUpstreamError` is raised with `retryable` false and a message saying the account has no credits

#### Scenario: Invalid key

- **WHEN** the API returns 401
- **THEN** `LLMUpstreamError` is raised with `retryable` false, and its message does not contain the key

#### Scenario: Timeout

- **WHEN** LiteLLM raises `Timeout`
- **THEN** `LLMUpstreamError` is raised with `retryable` true

### Requirement: Streaming estimation

The service SHALL provide `stream_estimation(transcription, settings=None, *, use_examples=True, evaluate=True, provider=None, model=None, use_cache=True)`, which returns an `EstimationStream`.

- **Checks first.** The transcription, the provider and the `model` override SHALL be checked when `stream_estimation()` is called, before any network request, raising the same errors as `generate_estimation()` (`ValueError`, `UnsupportedProviderError`, `ProviderNotConfiguredError`, `UnsupportedModelError`).
- **Same request.** The LiteLLM call SHALL be the one `generate_estimation()` sends for the same arguments (messages, system prompt with cache control, token limit, `prompt_cache_key`, per-model options), plus only `stream=True` and `stream_options={"include_usage": true}`.
- **Deltas.** Iterating the `EstimationStream` SHALL yield the estimation text, as non-empty string deltas, in the order the provider sends them. Thinking or reasoning content and refusal text SHALL NOT be yielded.
- **Result.** When the iteration ends normally, `stream.result` SHALL be the `EstimationResult` that a non-streaming call with the same provider response would produce:
  - the stripped text;
  - tokens normalised from the final usage chunk;
  - the cost, the evaluation, `use_examples` and `model`.

  Before that, `stream.result` SHALL be `None`. A stream that ends without a usage chunk SHALL raise a retryable `LLMUpstreamError`.
- **Incomplete answer.** A truncated, refused or empty answer SHALL raise `IncompleteEstimationError` from the iteration, after the last delta, and SHALL log `estimation_incomplete` with the usage, as for non-streaming calls.
- **Provider errors.** A provider error, raised when the stream opens or partway through it, SHALL raise `LLMUpstreamError` from the iteration, with the same mapping and the same `llm_request_failed` event as non-streaming calls. A connection lost partway SHALL be a retryable `LLMUpstreamError`.
- **Cancellation.** If the consumer closes the stream before it ends (`close()`, or the generator being garbage-collected or closed by the framework), the LiteLLM stream SHALL be closed, `estimation_cancelled` SHALL be logged with the call data known at that point (see `structured-logging`), and `stream.result` SHALL stay `None`. LiteLLM reports usage only at the end of a stream, so the token counts of a cancelled stream SHALL be null for both providers: never estimated.

#### Scenario: Anthropic deltas and result

- **WHEN** an Anthropic stream sends the text deltas "## Estimación", ": Web" and " …", then a chunk with `finish_reason` `stop` and a final usage chunk
- **THEN** iterating yields those three deltas in order, and `stream.result.estimation` is their concatenation (stripped), with the normalised usage and a positive cost

#### Scenario: OpenAI deltas and usage

- **WHEN** an OpenAI stream sends content deltas, then a chunk with `finish_reason` `stop`, then a final usage chunk with 6,800 prompt tokens of which 6,656 are cached
- **THEN** iterating yields the content deltas, and `stream.result` has `input_tokens` 144 and `cache_read_input_tokens` 6,656

#### Scenario: Same request as non-streaming

- **WHEN** the same transcription is estimated with `generate_estimation()` and with `stream_estimation()`, for either provider
- **THEN** both LiteLLM calls have the same model, messages, token limit, cache settings and model options, and the streaming one adds only `stream` and `stream_options`

#### Scenario: Invalid input fails before any request

- **WHEN** `stream_estimation()` is called with an empty transcription, an unregistered provider or a model of the other provider
- **THEN** the corresponding error is raised by the call itself, and no request is sent

#### Scenario: Truncated stream

- **WHEN** the stream ends with `finish_reason` `length`
- **THEN** every received delta has been yielded, then `IncompleteEstimationError` is raised and `estimation_incomplete` is logged with `cost_usd`

#### Scenario: Error partway through

- **WHEN** the LiteLLM stream raises an API error after two deltas
- **THEN** the two deltas are yielded, then `LLMUpstreamError` is raised, and one `llm_request_failed` event is logged

#### Scenario: Consumer stops early

- **WHEN** the consumer closes the stream after the first delta
- **THEN** the LiteLLM stream is closed, `estimation_cancelled` is logged with the provider request ID, the time to first token, the duration and null token counts, and `stream.result` is `None`

### Requirement: LiteLLM gateway

Every LLM call SHALL go through `litellm.completion()`, behind one seam in `app/services/llm_service.py`, so tests can replace it. The service SHALL NOT import a provider SDK.

**Each call:**

- names the model `<provider>/<model>` (`anthropic/claude-haiku-4-5`, `openai/gpt-4o-mini`…);
- passes that provider's API key from the settings explicitly (never through environment variables);
- uses a timeout of 60 seconds and 2 retries on transient errors (`num_retries`).

**Usage** SHALL be normalised to the service's four fields, for both providers and both modes:

- `cache_read_input_tokens`: the cache-read count (`cache_read_input_tokens`, or `prompt_tokens_details.cached_tokens`);
- `cache_creation_input_tokens`: the cache-write count (`cache_creation_input_tokens`, or `prompt_tokens_details.cache_write_tokens`), 0 when not reported;
- `input_tokens`: `prompt_tokens` minus the cache-read and cache-write tokens, because LiteLLM's `prompt_tokens` includes them;
- `output_tokens`: `completion_tokens`.

**`finish_reason`** SHALL decide the outcome:

- `stop` with non-empty text is a success;
- `length` is a truncated answer;
- `content_filter`, refusal text, or empty text is a refused or empty answer.

**Identifiers:** the model snapshot SHALL be taken from the response's `model`, and the provider request ID from LiteLLM's response headers (`llm_provider-request-id`), falling back to the response `id`.

**Cost** SHALL keep coming from `app/model_catalog.py`, not from LiteLLM's price map.

**Configuration:** LiteLLM SHALL be configured at import:

- the local model-price map only (`LITELLM_LOCAL_MODEL_COST_MAP=True`), so nothing is downloaded at start-up;
- telemetry off;
- no debug banner;
- its own logging left to the application's logging setup.

#### Scenario: One call path for both providers

- **WHEN** an estimation is generated with Anthropic and then with OpenAI
- **THEN** both calls go through the LiteLLM seam, with models `anthropic/claude-haiku-4-5` and `openai/gpt-4o-mini` and the matching API key, and no provider SDK client is created

#### Scenario: Usage normalised from LiteLLM

- **WHEN** an Anthropic response reports `prompt_tokens` 6,795, `cache_read_input_tokens` 6,736 and `completion_tokens` 828
- **THEN** the result has `input_tokens` 59, `cache_read_input_tokens` 6,736, `cache_creation_input_tokens` 0 and `output_tokens` 828, and a cost computed from the catalog

#### Scenario: OpenAI usage normalised

- **WHEN** an OpenAI response reports `prompt_tokens` 6,800 with `prompt_tokens_details.cached_tokens` 6,656
- **THEN** the result has `input_tokens` 144 and `cache_read_input_tokens` 6,656

#### Scenario: No download at import

- **WHEN** the service module is imported with no network
- **THEN** the import succeeds, and LiteLLM uses its bundled price map

#### Scenario: Key passed per call

- **WHEN** a call is made
- **THEN** the API key is passed as an argument of that call, and the service sets no API key environment variable
