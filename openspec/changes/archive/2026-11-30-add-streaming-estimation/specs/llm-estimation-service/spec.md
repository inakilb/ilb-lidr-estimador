# Spec

## ADDED Requirements

### Requirement: Streaming estimation

The service SHALL provide `stream_estimation(transcription, settings=None, *, use_examples=True, evaluate=True, model=None)`, which returns an `EstimationStream`.

- **Checks first.** The transcription, the provider and the `model` override SHALL be checked when `stream_estimation()` is called, before any network request, raising the same errors as `generate_estimation()` (`ValueError`, `UnsupportedProviderError`, `UnsupportedModelError`).
- **Same request.** The provider request SHALL be the one `generate_estimation()` sends for the same arguments (messages, system prompt with cache control, `max_tokens` / `max_completion_tokens`, `prompt_cache_key`, per-model options), plus only what the provider needs to stream:
  - Anthropic: the `messages.stream()` call;
  - OpenAI: `stream=True` and `stream_options={"include_usage": true}`.
- **Deltas.** Iterating the `EstimationStream` SHALL yield the estimation text, as non-empty string deltas, in the order the provider sends them. Thinking content and refusal text SHALL NOT be yielded.
- **Result.** When the iteration ends normally, `stream.result` SHALL be the `EstimationResult` that a non-streaming call with the same provider response would produce: stripped text, tokens normalised as for non-streaming calls, cost, evaluation, `use_examples` and `model`. Before that, `stream.result` SHALL be `None`.
- **Incomplete answer.** A truncated, refused or empty answer SHALL raise `IncompleteEstimationError` from the iteration, after the last delta, and SHALL log `estimation_incomplete` with the usage, as for non-streaming calls.
- **Provider errors.** A provider error, raised when the stream opens or partway through it, SHALL raise `LLMUpstreamError` from the iteration, with the same mapping and the same `llm_request_failed` event as non-streaming calls. A connection lost partway (an HTTP transport error) SHALL be a retryable `LLMUpstreamError`.
- **Cancellation.** If the consumer closes the stream before it ends (`close()`, or the generator being garbage-collected or closed by the framework), the provider stream SHALL be closed, `estimation_cancelled` SHALL be logged with the call data known at that point (see `structured-logging`), and `stream.result` SHALL stay `None`. Only usage reported by the provider SHALL be logged: unknown token counts are null, never estimated, and `cost_usd_known` covers only the known tokens.

#### Scenario: Anthropic deltas and result

- **WHEN** an Anthropic stream sends the text deltas "## Estimación", ": Web" and " …" and then ends with `stop_reason` `end_turn`
- **THEN** iterating yields those three deltas in order, and `stream.result.estimation` is their concatenation (stripped), with the final message's usage and a positive cost

#### Scenario: OpenAI deltas and usage

- **WHEN** an OpenAI stream sends content deltas, then a chunk with `finish_reason` `stop`, then a final usage chunk with 6,800 prompt tokens of which 6,656 are cached
- **THEN** iterating yields the content deltas, and `stream.result` has `input_tokens` 144 and `cache_read_input_tokens` 6,656

#### Scenario: Same request as non-streaming

- **WHEN** the same transcription is estimated with `generate_estimation()` and with `stream_estimation()`, for either provider
- **THEN** both requests have the same messages, system prompt, token limit, cache settings and model options

#### Scenario: Invalid input fails before any request

- **WHEN** `stream_estimation()` is called with an empty transcription, an unregistered provider or a model of the other provider
- **THEN** the corresponding error is raised by the call itself, and no request is sent

#### Scenario: Truncated stream

- **WHEN** the stream ends with `stop_reason` `max_tokens` (Anthropic) or `finish_reason` `length` (OpenAI)
- **THEN** every received delta has been yielded, then `IncompleteEstimationError` is raised and `estimation_incomplete` is logged with `cost_usd`

#### Scenario: Error partway through

- **WHEN** the provider stream raises an API error after two deltas
- **THEN** the two deltas are yielded, then `LLMUpstreamError` is raised, and one `llm_request_failed` event is logged

#### Scenario: Consumer stops early

- **WHEN** the consumer closes the stream after the first delta
- **THEN** the provider stream is closed, `estimation_cancelled` is logged with the provider request ID, the time to first token and the duration, and `stream.result` is `None`

## MODIFIED Requirements

### Requirement: Provider and model selection

The service SHALL use the provider and model from the settings (`LLM_PROVIDER`, `LLM_MODEL`). Providers SHALL be registered in a single mapping from provider name to its implementation: a generate function (one response) and a stream function (text deltas plus the final result). The `anthropic` and `openai` providers SHALL implement both. A provider name with no registered implementation SHALL raise `UnsupportedProviderError` without making any network call, in both modes.

#### Scenario: Anthropic default

- **WHEN** the settings use the defaults
- **THEN** the request goes to Anthropic with model `claude-haiku-4-5`

#### Scenario: OpenAI selected

- **WHEN** `LLM_PROVIDER=openai` and `OPENAI_API_KEY` are set, and `LLM_MODEL` is unset
- **THEN** the request goes to OpenAI with model `gpt-4o-mini`, and the result's `provider` is `openai`

#### Scenario: Unregistered provider

- **WHEN** the settings name a provider that has no registered implementation
- **THEN** `UnsupportedProviderError` is raised and no request is sent, both by `generate_estimation()` and by `stream_estimation()`

### Requirement: Estimation result

A successful call SHALL return an `EstimationResult` with:

- `estimation`: the text of the model's response;
- `model`: the model used, which is the request's `model` override when given, otherwise the configured model ID;
- `provider`;
- token usage: input, output, cache read and cache write tokens;
- `estimated_cost_usd`: the cost computed from the usage at the model's list prices (known for `claude-haiku-4-5`, `claude-haiku-5-5`, `gpt-4o-mini` and `gpt-6-luna`), or `None` when the model has no known price;
- `use_examples`: whether the system prompt included the examples;
- `evaluation`: the result of `evaluate_estimation` on the estimation text, computed by the service with no extra LLM call, or `None` when the request sets `evaluate` false;
- `llm_duration_ms`: the duration of the provider call, measured with a monotonic clock (for a stream, until its last event);
- `first_token_ms`: for a streamed call, the time from the start of the call to the first text delta; `None` for a non-streamed call.

#### Scenario: Successful estimation

- **WHEN** the model finishes normally (`stop_reason` is `end_turn`)
- **THEN** the result has a non-empty `estimation`, `model` `claude-haiku-4-5`, `provider` `anthropic`, the token counts, a positive `estimated_cost_usd` and a non-negative `llm_duration_ms`

#### Scenario: Evaluation attached

- **WHEN** an estimation is generated with `evaluate` true (the default)
- **THEN** the result's `evaluation` is the evaluation of that estimation's text, and the score is logged at INFO level

#### Scenario: Timing of a streamed call

- **WHEN** an estimation is streamed
- **THEN** `first_token_ms` is set and is not greater than `llm_duration_ms`; for a non-streamed call `first_token_ms` is `None`
