# Spec

## ADDED Requirements

### Requirement: Cached answers in the chat

An estimation served from the response cache SHALL be shown like any other, with a caption under it saying it comes from the cache and when it was stored. The metrics section SHALL show:

- for a hit: input and output tokens 0, cost "0 $", response time "—", plus a caption with the saved cost and the original date;
- for a miss or bypass: the real figures, as today, with the prompt cache visible in the input breakdown;
- in every case: a caption with the response cache status (hit, miss, bypass, disabled or unavailable, in Spanish).

The stored metrics summary SHALL gain `cache_status` and, on a hit, `cached_at` and `saved_cost_usd`.

#### Scenario: Second identical message

- **WHEN** the cache is available and the same transcription is sent twice with the same options
- **THEN** the second reply carries the "desde caché" caption, makes no LLM call, and the metrics show cost 0 and the saved cost

#### Scenario: Cache down

- **WHEN** `REDIS_URL` is set but Redis is not running or refuses the credentials
- **THEN** the estimation works, and the metrics say the cache is unavailable

## MODIFIED Requirements

### Requirement: Estimation options

The sidebar SHALL have an "Opciones" section, right below the metrics section, with the five request options the API accepts:

- **Provider**: a selector listing the providers available to the service (registered, with an API key configured), the configured `LLM_PROVIDER` first and selected by default. Providers without a key SHALL be named in a caption with the variable to set, never with a value.
- **Model**: a selector listing the models of `app.model_catalog.MODELS` whose provider is the selected provider, the provider's default model first: the configured `LLM_MODEL` (also when it is not in the catalog) for the configured provider, the catalog default for the other one. It SHALL default to that model, and SHALL reset to it when the selected provider changes.
- **Use examples** (`use_examples`): a toggle, on by default.
- **Evaluate** (`evaluate`): a toggle, on by default.
- **Use cache** (`use_cache`): a toggle, on by default; when the cache is disabled (`REDIS_URL` empty) it SHALL be shown disabled with a caption saying how to turn the cache on.

The selected values SHALL be kept in `st.session_state` across reruns. When the settings are invalid, the section SHALL show the configuration warning (`describe_config_error()`, no values) in place of the provider and model selectors, and the toggles SHALL still be shown.

#### Scenario: Defaults

- **WHEN** the app is loaded with `LLM_PROVIDER=anthropic`, only `ANTHROPIC_API_KEY` set and no `LLM_MODEL`
- **THEN** the provider selector offers only `anthropic`, a caption says `OPENAI_API_KEY` is needed for `openai`, the model selector offers `claude-haiku-4-5` and `claude-haiku-5-5` with `claude-haiku-4-5` selected, and the toggles are on

#### Scenario: Both providers available

- **WHEN** the app is loaded with `LLM_PROVIDER=anthropic` and both API keys set
- **THEN** the provider selector offers `anthropic` then `openai`, with `anthropic` selected

#### Scenario: Provider changed

- **WHEN** both API keys are set and the user selects `openai` after having selected `claude-haiku-5-5`
- **THEN** the model selector offers only the OpenAI catalog models, with `gpt-4o-mini` selected

#### Scenario: Cache switch without a cache

- **WHEN** the app is loaded with `REDIS_URL` empty
- **THEN** the "Usar caché" toggle is disabled and a caption says to set `REDIS_URL` to turn the cache on

#### Scenario: Cache bypassed from the chat

- **WHEN** the cache is available, a transcription has been estimated, the user turns "Usar caché" off and sends it again
- **THEN** the LLM is called, the reply's status is `bypass`, and the next identical message with the toggle on is a hit with the new estimation

#### Scenario: Invalid configuration

- **WHEN** the app is loaded and the key of the configured provider is missing
- **THEN** the options section shows a warning naming the missing variable, no key value appears, and the toggles are shown
