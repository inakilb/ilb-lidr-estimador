# Spec

## MODIFIED Requirements

### Requirement: Fallback list

When `LLM_PROVIDERS` lists more than one provider (see `app-config`), every estimation request SHALL have a fallback list:

- `LLM_PROVIDERS` with the request's provider removed (the provider it uses: `LLM_PROVIDER`, or the request's `provider` override);
- the configured order kept;
- each entry using that provider's default model: `LLM_MODEL` for the configured provider; for any other, the first entry of its model list (`ANTHROPIC_MODELS`, `OPENAI_MODELS`, `GEMINI_MODELS`), or the catalog default (`DEFAULT_MODELS`) when the list is empty.

The list SHALL apply also when the request overrides `provider` or `model`. Without `LLM_PROVIDERS`, or with a single provider, the list SHALL be empty and no request SHALL fall back.

#### Scenario: Primary first, then the others in order

- **WHEN** `LLM_PROVIDERS=anthropic,openai` and a request with default options fails with a 529
- **THEN** the service calls OpenAI with `gpt-4o-mini`, and the result's `provider` is `openai`

#### Scenario: Request on a later provider

- **WHEN** `LLM_PROVIDERS=anthropic,openai,gemini` and a request with `provider` `openai` fails with a 529
- **THEN** its fallback list is `anthropic` (with `LLM_MODEL`), then `gemini` (with its default model)

#### Scenario: Fallback uses the list's default

- **WHEN** `LLM_PROVIDERS=anthropic,gemini`, `GEMINI_MODELS=gemini-4-hydrogen` and a request on Anthropic fails with a 529
- **THEN** the service falls back to Gemini with `gemini-4-hydrogen`

#### Scenario: Request with its own model

- **WHEN** `LLM_PROVIDERS=anthropic,openai` and a request with `model` `claude-haiku-5-5` fails with a timeout
- **THEN** the service falls back to OpenAI with `gpt-4o-mini`

#### Scenario: No list configured

- **WHEN** `LLM_PROVIDERS` is empty and the provider fails with a 529
- **THEN** the error is reported as before, and no other provider is called
