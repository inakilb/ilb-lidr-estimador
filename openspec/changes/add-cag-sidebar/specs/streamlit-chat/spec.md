# Spec

## ADDED Requirements

### Requirement: CAG context sidebar

The app SHALL show a sidebar (`st.sidebar`) on every run, with these read-only sections below the metrics section:

- **Configured model**: the provider and model from `get_settings()`. When the settings are invalid, a warning with `describe_config_error()` (field names and reasons, no values) instead.
- **System prompt**: the exact text of `build_system_prompt()`, the prompt the service sends, in a read-only code block, with its length in characters.
- **CAG context**: every entry of `ESTIMATION_EXAMPLES`, in order, each in its own expander showing its `meeting_summary` and its `estimation` (rendered as Markdown), with the number of examples in the section heading.

The sidebar SHALL NOT make any LLM call, and SHALL NOT show any API key.

#### Scenario: Sidebar on first load

- **WHEN** the app is loaded with a valid configuration and no conversation
- **THEN** the sidebar shows the configured provider and model, a code block whose text equals `build_system_prompt()`, and one expander per `ESTIMATION_EXAMPLES` entry

#### Scenario: Examples shown in full

- **WHEN** the expander of an example is opened
- **THEN** it shows that example's `meeting_summary` and its `estimation`

#### Scenario: Invalid configuration

- **WHEN** the app is loaded and the key of the configured provider is missing
- **THEN** the configured-model section shows a warning naming the missing variable, the system prompt and the examples are still shown, and no key value appears

### Requirement: Last estimation metrics

When a turn produces an estimation, its stored reply SHALL include a summary of the `EstimationResult`: `provider`, `model`, `input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `output_tokens`, `estimated_cost_usd`, `llm_duration_ms`, `first_token_ms`, `use_examples`, and, when evaluated, `score` and the names of the failed checks. The summary SHALL NOT include the transcription, the estimation text or any key.

The first sidebar section SHALL show the metrics of the latest turn that produced an estimation:

- provider and model;
- input tokens, as the total sent (uncached + cache read + cache write), with the parts;
- output tokens;
- response time (`llm_duration_ms`) and time to first token, both in seconds;
- cost in USD;
- evaluation score and the failed checks, when evaluated.

Numbers SHALL use the Spanish format (thousands with a dot, decimals with a comma). The section SHALL be drawn at the end of the run, so it shows the estimation just streamed. When no turn has produced an estimation, it SHALL say that no estimation has been made yet. When the latest turn did not produce an estimation (error, invalid input or interruption), it SHALL say so, and keep showing the metrics of the last estimation.

#### Scenario: Metrics after an estimation

- **WHEN** an estimation finishes with 111 uncached, 6,736 cache-read and 0 cache-write input tokens, 850 output tokens, a cost of 0.0129 USD and a response time of 8,776 ms
- **THEN** the metrics section shows the model, 6.847 input tokens with the parts, 850 output tokens, 8,8 s, the cost and the score, in the same run that streamed it

#### Scenario: Latest estimation wins

- **WHEN** two transcriptions are estimated one after the other
- **THEN** the metrics are those of the second estimation

#### Scenario: No estimation yet

- **WHEN** the app is loaded with no conversation
- **THEN** the metrics section says that no estimation has been made yet

#### Scenario: Latest turn failed

- **WHEN** an estimation succeeds and the next transcription fails with an upstream error
- **THEN** the metrics section says the last call did not produce an estimation and still shows the metrics of the first one

#### Scenario: Nothing secret in the summary

- **WHEN** a successful turn's stored reply is inspected
- **THEN** its metrics summary contains neither the transcription, nor the estimation text, nor the API key
