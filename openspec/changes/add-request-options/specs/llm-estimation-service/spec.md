# Spec

## MODIFIED Requirements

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

### Requirement: Prompt caching

On Anthropic, the system prompt SHALL be sent as a single content block marked with `cache_control: {"type": "ephemeral"}`. The default system prompt (with examples) SHALL be at least 4,096 tokens long, the minimum cacheable prefix for `claude-haiku-4-5`. The prompt without examples is shorter and is not required to reach that minimum, so it may not be cached. On OpenAI, caching is automatic for prompts of 1,024 tokens or more. The service SHALL send a fixed `prompt_cache_key` per prompt variant, so that requests sharing the same system prompt are routed to the same cache.

#### Scenario: Prompt long enough to cache

- **WHEN** the default system prompt tokens are counted for `claude-haiku-4-5`
- **THEN** the count is at least 4,096

#### Scenario: Second call reads from cache

- **WHEN** two estimations with the default prompt are generated less than 5 minutes apart
- **THEN** the second response reports `cache_read_input_tokens` greater than 0

#### Scenario: Separate cache key without examples

- **WHEN** an OpenAI request uses the prompt without examples
- **THEN** its `prompt_cache_key` differs from the one used with examples

### Requirement: Estimation result

A successful call SHALL return an `EstimationResult` with:

- `estimation`: the text of the model's response;
- `model`: the model used, which is the request's `model` override when given, otherwise the configured model ID;
- `provider`;
- token usage: input, output, cache read and cache write tokens;
- `estimated_cost_usd`: the cost computed from the usage at the model's list prices (known for `claude-haiku-4-5`, `claude-haiku-5-5`, `gpt-4o-mini` and `gpt-6-luna`), or `None` when the model has no known price;
- `use_examples`: whether the system prompt included the examples;
- `evaluation`: the result of `evaluate_estimation` on the estimation text, computed by the service with no extra LLM call, or `None` when the request sets `evaluate` false.

#### Scenario: Successful estimation

- **WHEN** the model finishes normally (`stop_reason` is `end_turn`)
- **THEN** the result has a non-empty `estimation`, `model` `claude-haiku-4-5`, `provider` `anthropic`, the token counts, and a positive `estimated_cost_usd`

#### Scenario: Evaluation attached

- **WHEN** an estimation is generated with `evaluate` true (the default)
- **THEN** the result's `evaluation` is the evaluation of that estimation's text, and the score is logged at INFO level
