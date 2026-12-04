# Spec

## ADDED Requirements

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

## MODIFIED Requirements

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
