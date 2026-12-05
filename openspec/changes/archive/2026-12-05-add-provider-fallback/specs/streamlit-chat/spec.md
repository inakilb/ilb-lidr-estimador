# Spec

## ADDED Requirements

### Requirement: Fallback shown in the chat

**Under the answer:** an estimation answered by a fallback provider SHALL show a caption with:

- the provider and model that answered;
- the requested provider and model;
- the reason, in Spanish (for example "Respondida por openai · gpt-4o-mini: anthropic · claude-haiku-4-5 no respondió (error del servidor o sobrecarga)").

**Metrics:** the metrics section SHALL show the same note, and its figures (tokens, cost, time) SHALL be those of the fallback call. The stored metrics summary SHALL gain `fallback_from_provider`, `fallback_from_model` and `fallback_reason` (null when no fallback was used).

**Options:** the options section SHALL show the fallback order for the selected provider ("Respaldo: openai · gpt-4o-mini", with several providers joined by "→" in the configured order), or say that none is configured and that `LLM_PROVIDERS` sets it.

#### Scenario: Answer from the fallback

- **WHEN** `LLM_PROVIDERS=anthropic,openai`, the requested provider fails with a 529 and OpenAI answers
- **THEN** the reply carries the fallback caption, and the metrics show the fallback's provider, model, tokens and cost and the note

#### Scenario: Fallback configuration visible

- **WHEN** the app is loaded with `LLM_PROVIDERS=anthropic,openai`
- **THEN** with `anthropic` selected the options section shows "Respaldo: openai · gpt-4o-mini", and with `openai` selected "Respaldo: anthropic · claude-haiku-4-5"; without `LLM_PROVIDERS`, a caption mentions it
