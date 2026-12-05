# Spec

## ADDED Requirements

### Requirement: Provider order

The settings SHALL include `LLM_PROVIDERS`: the providers in fallback order, comma-separated (for example `anthropic,openai`), spaces around names ignored. Empty or unset means only `LLM_PROVIDER`, with no fallback (the default).

When set:

- every name SHALL be a registered provider (`anthropic` or `openai` today);
- no name SHALL appear twice;
- `LLM_PROVIDER` SHALL be in the list;
- every listed provider's API key SHALL be set.

Each provider uses its default model: `LLM_MODEL` for `LLM_PROVIDER`, the catalog default for the others.

Each broken rule SHALL be a configuration error that names the variable (`llm_providers`, or the missing `<PROVIDER>_API_KEY`), never a value. `.env.example` SHALL list `LLM_PROVIDERS` with an empty value and a comment.

#### Scenario: No list by default

- **WHEN** `LLM_PROVIDERS` is not set
- **THEN** the settings load with no fallback

#### Scenario: Ordered list

- **WHEN** `LLM_PROVIDER=anthropic`, `LLM_PROVIDERS=anthropic, openai` and both keys are set
- **THEN** the provider order is `anthropic`, `openai`

#### Scenario: Primary not in the list

- **WHEN** `LLM_PROVIDER=anthropic` and `LLM_PROVIDERS=openai`
- **THEN** loading the settings fails with an error naming `llm_providers`

#### Scenario: Unknown or repeated provider

- **WHEN** `LLM_PROVIDERS=anthropic,gemini` (not registered yet) or `LLM_PROVIDERS=anthropic,anthropic`
- **THEN** loading the settings fails with an error naming `llm_providers`

#### Scenario: Listed provider without a key

- **WHEN** `LLM_PROVIDERS=anthropic,openai` and `OPENAI_API_KEY` is not set
- **THEN** loading the settings fails with an error naming `OPENAI_API_KEY`
