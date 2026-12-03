# Spec

## MODIFIED Requirements

### Requirement: Provider and model selection

The service SHALL use the provider and model from the settings (`LLM_PROVIDER`, `LLM_MODEL`), unless the call overrides them with the `provider` and `model` request options (`request-options`). Both `generate_estimation()` and `stream_estimation()` SHALL accept `provider` and `model` and apply the same rules. Providers SHALL be registered in a single mapping from provider name to its implementation: a generate function (one response) and a stream function (text deltas plus the final result). The `anthropic` and `openai` providers SHALL implement both. A provider name with no registered implementation SHALL raise `UnsupportedProviderError` without making any network call, in both modes. A provider whose API key is not set SHALL raise `ProviderNotConfiguredError` without making any network call, in both modes. The service SHALL expose the list of providers that are registered and have an API key configured, configured provider first, for the chat UI.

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

- **WHEN** the settings name a provider that has no registered implementation
- **THEN** `UnsupportedProviderError` is raised and no request is sent, both by `generate_estimation()` and by `stream_estimation()`
