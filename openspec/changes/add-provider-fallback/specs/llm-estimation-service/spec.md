# Spec

## MODIFIED Requirements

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
