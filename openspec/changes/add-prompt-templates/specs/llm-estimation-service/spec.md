# Spec

## MODIFIED Requirements

### Requirement: System prompt content

The system prompt SHALL contain:

- the role of an expert software estimator;
- the estimation rules used by the examples: blended rate of 62.5 EUR/h, even hours, 15% contingency, prices excluding VAT, weeks = ceil(total hours / (FTE × 30)), and the seven-section structure;
- the instruction to write the whole estimation in Spanish, with Spanish section headings;
- every example of the prompt version (`load_examples()`, see `prompt-templates`), verbatim, unless the request sets `use_examples` false (see `request-options`), in which case it SHALL contain no examples and no reference to them.

Each variant of the system prompt (with and without examples) SHALL be deterministic: the same text on every call, with no timestamps or per-request data.

The system prompt and the user message SHALL be rendered by the prompt loader from the templates of prompt version `v1` (see `prompt-templates`). The service SHALL NOT hold prompt text or examples in Python: `build_system_prompt()` and `build_user_message()` SHALL delegate to the loader.

#### Scenario: All examples injected

- **WHEN** the system prompt is built with examples (the default)
- **THEN** it contains the `meeting_summary` and the `estimation` of every entry returned by `load_examples()`

#### Scenario: Spanish output requested

- **WHEN** the system prompt is read, with or without examples
- **THEN** it instructs the model to answer in Spanish and lists the Spanish section headings to use

#### Scenario: Deterministic prompt

- **WHEN** the system prompt is built twice with the same `use_examples` value
- **THEN** both results are byte-for-byte identical

#### Scenario: Prompt rendered from the templates

- **WHEN** an estimation is generated for a transcription, with or without examples
- **THEN** the system message sent to the LLM is the text of `render_system_prompt(use_examples)` and the user message is `render_user_message(transcription)`, both from version `v1`
