# Spec

## ADDED Requirements

### Requirement: Gemini request

The Gemini request SHALL be a chat completion through LiteLLM with model `gemini/<model>` and the `GEMINI_API_KEY` from the settings. It has two messages:

- a `system` message containing the system prompt as plain text, which LiteLLM sends as Gemini's system instruction;
- a `user` message containing the wrapped transcription.

The request SHALL also carry `max_completion_tokens=16000` and the model's entry from the per-model request options.

It SHALL NOT send sampling parameters, `cache_control` or `prompt_cache_key`: Gemini caches repeated prompt prefixes implicitly.

The response SHALL be handled as described in `LiteLLM gateway`: LiteLLM reports Gemini's finish reasons in OpenAI style (`stop`, `length`, `content_filter`). Gemini usage SHALL be reported in the same fields as the other providers'. LiteLLM's `prompt_tokens` includes the implicitly cached tokens (`prompt_tokens_details.cached_tokens`), and its `completion_tokens` includes the thinking tokens, which Gemini bills as output.

#### Scenario: Gemini request shape

- **WHEN** an estimation is generated with `LLM_PROVIDER=gemini`
- **THEN** the LiteLLM call has model `gemini/gemini-3.5-flash-lite`, the Gemini key, exactly a `system` and a `user` message with a plain-text system prompt, `max_completion_tokens` 16000, and no `temperature`, `cache_control` or `prompt_cache_key`

#### Scenario: Gemini usage normalized

- **WHEN** a Gemini response reports 6,900 prompt tokens of which 6,144 are cached, and 1,900 completion tokens
- **THEN** the result has `input_tokens` 756, `cache_read_input_tokens` 6,144, `output_tokens` 1,900, and a cost from the catalog

#### Scenario: Gemini truncated

- **WHEN** the Gemini response has `finish_reason` `length`
- **THEN** `IncompleteEstimationError` is raised

#### Scenario: Gemini streamed

- **WHEN** `stream_estimation()` is called with `provider="gemini"`
- **THEN** the deltas are yielded and the result has the Gemini provider, model and usage

## MODIFIED Requirements

### Requirement: Provider and model selection

The service SHALL use the provider and model from the settings (`LLM_PROVIDER`, `LLM_MODEL`), unless the call overrides them with the `provider` and `model` request options (`request-options`). Both `generate_estimation()` and `stream_estimation()` SHALL accept `provider` and `model` and apply the same rules.

**Registration.** Providers SHALL be registered in a single mapping from provider name to what the LiteLLM call needs: the model prefix and the settings field holding the API key. The `anthropic`, `openai` and `gemini` providers SHALL be registered, and all three SHALL support both modes through the same LiteLLM call path (`LiteLLM gateway`).

**Errors.** In both modes, without making any network call:

- a provider name with no registration SHALL raise `UnsupportedProviderError`;
- a provider whose API key is not set SHALL raise `ProviderNotConfiguredError`.

**Listing.** The service SHALL expose:

- the list of providers that are registered and have an API key configured, configured provider first;
- for each provider, its default model (`LLM_MODEL` for the configured provider, else the first entry of its model list, else its catalog default) and the models it offers (`app-config`, "Model lists per provider"), default first.

#### Scenario: Anthropic default

- **WHEN** the settings use the defaults
- **THEN** the request goes to Anthropic with model `claude-haiku-4-5`

#### Scenario: OpenAI selected

- **WHEN** `LLM_PROVIDER=openai` and `OPENAI_API_KEY` are set, and `LLM_MODEL` is unset
- **THEN** the request goes to OpenAI with model `gpt-4o-mini`, and the result's `provider` is `openai`

#### Scenario: Gemini selected

- **WHEN** `LLM_PROVIDER=gemini` and `GEMINI_API_KEY` are set, and `LLM_MODEL` is unset
- **THEN** the request goes to Gemini with model `gemini-3.5-flash-lite`, and the result's `provider` is `gemini`

#### Scenario: Provider chosen per call

- **WHEN** `LLM_PROVIDER=anthropic`, the OpenAI and Gemini keys are set, and `stream_estimation()` is called with `provider="gemini"`
- **THEN** the stream goes to Gemini with its default model, and the result's `provider` is `gemini`

#### Scenario: Provider without a key

- **WHEN** a call asks for a provider whose API key is not set
- **THEN** `ProviderNotConfiguredError` is raised and no request is sent, both by `generate_estimation()` and by `stream_estimation()`

#### Scenario: Available providers

- **WHEN** `LLM_PROVIDER=openai` and the three API keys are set
- **THEN** the available providers are `openai`, then `anthropic`, then `gemini`; with only `OPENAI_API_KEY` set, only `openai`

#### Scenario: Unregistered provider

- **WHEN** the settings name a provider that has no registration
- **THEN** `UnsupportedProviderError` is raised and no request is sent, both by `generate_estimation()` and by `stream_estimation()`

### Requirement: Prompt caching

On Anthropic, the system prompt SHALL be sent as a single content block marked with `cache_control: {"type": "ephemeral"}`, which LiteLLM passes through to the Anthropic API. The default system prompt (with examples) SHALL be at least 4,096 tokens long, the minimum cacheable prefix for `claude-haiku-4-5`. The prompt without examples is shorter and is not required to reach that minimum, so it may not be cached.

On OpenAI, caching is automatic for prompts of 1,024 tokens or more. The service SHALL send a fixed `prompt_cache_key` per prompt variant, so that requests sharing the same system prompt are routed to the same cache.

On Gemini, caching is implicit: repeated prompt prefixes are cached and reported as cached tokens with no request parameter, so the service SHALL send none.

#### Scenario: Prompt long enough to cache

- **WHEN** the default system prompt tokens are counted for `claude-haiku-4-5`
- **THEN** the count is at least 4,096

#### Scenario: Second call reads from cache

- **WHEN** two estimations with the default prompt are generated less than 5 minutes apart
- **THEN** the second response reports `cache_read_input_tokens` greater than 0

#### Scenario: Cache marker sent to Anthropic

- **WHEN** an estimation is generated with Anthropic
- **THEN** the LiteLLM call's system message is one text block with `cache_control` `{"type": "ephemeral"}`

#### Scenario: Separate cache key without examples

- **WHEN** an OpenAI request uses the prompt without examples
- **THEN** its `prompt_cache_key` differs from the one used with examples

#### Scenario: No cache parameters for Gemini

- **WHEN** an estimation is generated with Gemini
- **THEN** the call has neither `cache_control` nor `prompt_cache_key`

### Requirement: Supported models

The service SHALL support the fifteen catalog models (`model-catalog`), with per-model request options taken from one table keyed by model ID and applied by every provider. Every model that thinks by default SHALL run at low effort, or below:

- **No options** (no `effort`, `thinking`, `reasoning_effort` or thinking level):
  - `claude-haiku-4-5`: it does not accept `effort`, and thinking stays off;
  - `gpt-4o-mini`: it does not reason;
  - `gemini-3.5-flash-lite` and `gemini-3.1-flash-lite`: their default thinking level is `minimal`, already below low.
- **`output_config: {"effort": "low"}`, without setting `thinking`**: `claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-sonnet-5`, `claude-opus-5-5`. Their default adaptive thinking applies at low effort.
- **`reasoning_effort: "low"`**: `gpt-6-luna`, `gpt-6.2-sol`, `gpt-6.1-sol`, `gpt-6.2-astra`.
- **`reasoning_effort: "low"`, which LiteLLM sends as Gemini's `thinkingLevel: "low"`**: `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-4-carbon`.

Any other configured model ID SHALL be sent without extra options.

#### Scenario: Haiku 4.5 request

- **WHEN** the model is `claude-haiku-4-5`
- **THEN** the request contains neither `output_config` nor `thinking`

#### Scenario: Claude models with effort

- **WHEN** the model is `claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-sonnet-5` or `claude-opus-5-5`
- **THEN** the request contains `output_config.effort` `low` and no `thinking` field, and the result's `model` is that model

#### Scenario: GPT-4o mini request

- **WHEN** `LLM_PROVIDER=openai` and `LLM_MODEL` is unset
- **THEN** the request goes to `gpt-4o-mini` with no `reasoning_effort`

#### Scenario: OpenAI reasoning models

- **WHEN** the model is `gpt-6-luna`, `gpt-6.2-sol`, `gpt-6.1-sol` or `gpt-6.2-astra`
- **THEN** the request contains `reasoning_effort` `low`, and the result's `model` is that model

#### Scenario: Gemini thinking levels

- **WHEN** the model is `gemini-4-hydrogen`, `gemini-3.8-flash` or `gemini-4-carbon`
- **THEN** the request contains `reasoning_effort` `low`; with `gemini-3.5-flash-lite` or `gemini-3.1-flash-lite` it contains no reasoning option

#### Scenario: Thinking blocks ignored

- **WHEN** a response contains `thinking` blocks before the `text` blocks
- **THEN** `estimation` contains only the text of the `text` blocks

### Requirement: LiteLLM gateway

Every LLM call SHALL go through `litellm.completion()`, behind one seam in `app/services/llm_service.py`, so tests can replace it. The service SHALL NOT import a provider SDK.

**Each call:**

- names the model `<provider>/<model>` (`anthropic/claude-haiku-4-5`, `openai/gpt-4o-mini`, `gemini/gemini-3.5-flash-lite`…);
- passes that provider's API key from the settings explicitly (never through environment variables);
- uses a timeout of 60 seconds and 2 retries on transient errors (`num_retries`).

**Usage** SHALL be normalised to the service's four fields, for every provider and both modes:

- `cache_read_input_tokens`: the cache-read count (`cache_read_input_tokens`, or `prompt_tokens_details.cached_tokens`);
- `cache_creation_input_tokens`: the cache-write count (`cache_creation_input_tokens`, or `prompt_tokens_details.cache_write_tokens`), 0 when not reported;
- `input_tokens`: `prompt_tokens` minus the cache-read and cache-write tokens, because LiteLLM's `prompt_tokens` includes them;
- `output_tokens`: `completion_tokens`, which includes any reasoning or thinking tokens.

**`finish_reason`** SHALL decide the outcome:

- `stop` with non-empty text is a success;
- `length` is a truncated answer;
- `content_filter`, refusal text, or empty text is a refused or empty answer.

**Identifiers:** the model snapshot SHALL be taken from the response's `model`, and the provider request ID from LiteLLM's response headers (`llm_provider-request-id`), falling back to the response `id`.

**Cost** SHALL keep coming from `app/model_catalog.py`, with the prices in force on the day of the call, not from LiteLLM's price map.

**Configuration:** LiteLLM SHALL be configured at import:

- the local model-price map only (`LITELLM_LOCAL_MODEL_COST_MAP=True`), so nothing is downloaded at start-up;
- telemetry off;
- no debug banner;
- its own logging left to the application's logging setup.

#### Scenario: One call path for all providers

- **WHEN** an estimation is generated with Anthropic, then with OpenAI, then with Gemini
- **THEN** the three calls go through the LiteLLM seam, with models `anthropic/claude-haiku-4-5`, `openai/gpt-4o-mini` and `gemini/gemini-3.5-flash-lite` and the matching API key, and no provider SDK client is created

#### Scenario: Usage normalised from LiteLLM

- **WHEN** an Anthropic response reports `prompt_tokens` 6,795, `cache_read_input_tokens` 6,736 and `completion_tokens` 828
- **THEN** the result has `input_tokens` 59, `cache_read_input_tokens` 6,736, `cache_creation_input_tokens` 0 and `output_tokens` 828, and a cost computed from the catalog

#### Scenario: OpenAI usage normalised

- **WHEN** an OpenAI response reports `prompt_tokens` 6,800 with `prompt_tokens_details.cached_tokens` 6,656
- **THEN** the result has `input_tokens` 144 and `cache_read_input_tokens` 6,656
