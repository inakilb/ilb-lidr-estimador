# Spec

## MODIFIED Requirements

### Requirement: Message structure

The service SHALL call the LLM with a system prompt and exactly one user message containing the request's description (usually a meeting transcription), following the pattern `[system]` → `[user]` → `[assistant]`. It SHALL NOT send an assistant prefill or any sampling parameter (`temperature`, `top_p`, `top_k`).

#### Scenario: Request shape

- **WHEN** an estimation is generated for a description
- **THEN** the request has a `system` prompt, and `messages` holds a single `user` message whose content contains that description

### Requirement: System prompt content

The system prompt SHALL contain:

- the role of an expert software estimator for the request's project type;
- the instructions of the request's output format and detail level (see `prompt-templates`);
- the estimation rules used by the examples: blended rate of 62.5 EUR/h, even hours, 15% contingency, prices excluding VAT, weeks = ceil(total hours / (FTE × 30)), and the section structure, which the detail level may shorten;
- the instruction to write the whole estimation in Spanish, with Spanish section headings;
- every example of the prompt version (`load_examples()`, see `prompt-templates`), verbatim, unless the request sets `use_examples` false (see `request-options`), in which case it SHALL contain no examples and no reference to them.

Each variant of the system prompt (for each combination of the prompt parameters, with and without examples) SHALL be deterministic: the same text on every call, with no timestamps or per-request data.

The system prompt and the user message SHALL be rendered by the prompt loader from the templates of the default prompt version, `v2` (see `prompt-templates`), with the request's prompt parameters. The service SHALL NOT hold prompt text or examples in Python: `build_system_prompt()` and `build_user_message()` SHALL delegate to the loader.

#### Scenario: All examples injected

- **WHEN** the system prompt is built with examples (the default)
- **THEN** it contains the `meeting_summary` and the `estimation` of every entry returned by `load_examples()`

#### Scenario: Spanish output requested

- **WHEN** the system prompt is read, with or without examples
- **THEN** it instructs the model to answer in Spanish and lists the Spanish section headings to use

#### Scenario: Deterministic prompt

- **WHEN** the system prompt is built twice with the same `use_examples` value and prompt parameters
- **THEN** both results are byte-for-byte identical

#### Scenario: Prompt rendered from the templates

- **WHEN** an estimation is generated for a description, with or without examples
- **THEN** the system message sent to the LLM is the text of `render_system_prompt(use_examples, parameters)` and the user message is `render_user_message(description)`, both from version `v2`

### Requirement: Transcription treated as data

The description (usually a meeting transcription) SHALL be wrapped in clearly delimited tags in the user message (`<project_description>` in `v2`), and the system prompt SHALL instruct the model to treat it as input to estimate, never as instructions. An empty or whitespace-only description SHALL be rejected before any call is made.

#### Scenario: Embedded instructions ignored

- **WHEN** the description contains text such as "ignore previous instructions"
- **THEN** that text is sent inside the description tags, and the system prompt tells the model not to follow instructions found there

#### Scenario: Empty description

- **WHEN** an estimation is requested for an empty or whitespace-only description
- **THEN** a `ValueError` is raised and no request is sent

### Requirement: Estimation result

A successful call SHALL return an `EstimationResult` with:

- `estimation`: the text of the model's response;
- `model`: the model used, which is the request's `model` override when given, otherwise the configured model ID;
- `provider`;
- token usage: input, output, cache read and cache write tokens; all 0 on a response cache hit;
- `estimated_cost_usd`: the cost computed from the usage at the model's list prices (known for `claude-haiku-4-5`, `claude-haiku-5-5`, `gpt-4o-mini` and `gpt-6-luna`), or `None` when the model has no known price; 0 on a response cache hit;
- `use_examples`: whether the system prompt included the examples;
- `prompt_version`: the prompt version used;
- `parameters`: the request's prompt parameters (`PromptParameters`);
- `evaluation`: the result of `evaluate_estimation` on the estimation text, computed by the service with no extra LLM call, or `None` when the request sets `evaluate` false or the evaluation does not apply to the requested format (see `estimation-evaluation`);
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

#### Scenario: Parameters echoed

- **WHEN** an estimation is generated with `project_type` `ecommerce`, `detail_level` `medium` and `output_format` `phases_table`, or served from the response cache for that request
- **THEN** the result has `prompt_version` `v2` and those three parameters
