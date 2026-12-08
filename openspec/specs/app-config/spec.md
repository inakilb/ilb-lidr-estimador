# Spec

## Purpose

Defines how the estimator service loads its configuration: the sources and their precedence, the defaults (Anthropic as the default provider, and a model that follows the provider), value validation, the optional provider order for fallback (`LLM_PROVIDERS`), the per-provider model lists (`ANTHROPIC_MODELS`, `OPENAI_MODELS`, `GEMINI_MODELS`), the optional response cache settings (Redis URL without credentials, separate user and password, TTL), how API keys and the Redis password are kept secret, cached access through `get_settings()`, and the committed `.env.example` template.

## Requirements

### Requirement: Settings loaded from environment and .env

`app/config.py` SHALL define a Pydantic `BaseSettings` class that reads `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `LLM_PROVIDER`, `LLM_MODEL`, `APP_ENV`, `LOG_LEVEL` and `CORS_ALLOWED_ORIGINS` from process environment variables and from a `.env` file at the repository root. Process environment variables SHALL take precedence over `.env`. Variable names SHALL be case-insensitive, and unknown variables SHALL be ignored.

#### Scenario: Values read from .env

- **WHEN** `.env` contains `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY=sk-test`
- **THEN** the settings expose provider `anthropic` and that API key

#### Scenario: Environment overrides .env

- **WHEN** `.env` contains `LOG_LEVEL=DEBUG` and the process environment has `LOG_LEVEL=INFO`
- **THEN** the settings expose log level `INFO`

### Requirement: Defaults

When a variable is unset or set to an empty value, the settings SHALL use these defaults: `LLM_PROVIDER=anthropic`, `APP_ENV=development`, `LOG_LEVEL=DEBUG`. When `LLM_MODEL` is unset or empty, it SHALL default to the first entry of the configured provider's model list (`ANTHROPIC_MODELS`, `OPENAI_MODELS` or `GEMINI_MODELS`). When that list is empty too, it defaults to the provider's catalog default: `claude-haiku-4-5` for `anthropic`, `gpt-4o-mini` for `openai` and `gemini-3.5-flash-lite` for `gemini`. API keys SHALL have no default.

#### Scenario: Only the Anthropic key is set

- **WHEN** only `ANTHROPIC_API_KEY` is set
- **THEN** provider is `anthropic`, model is `claude-haiku-4-5`, environment is `development` and log level is `DEBUG`

#### Scenario: Empty values in .env behave as unset

- **WHEN** `.env` is a copy of `.env.example` with only `ANTHROPIC_API_KEY` filled in
- **THEN** settings load with the defaults and no validation error

#### Scenario: Model follows the provider

- **WHEN** `LLM_PROVIDER=openai`, `OPENAI_API_KEY` is set and `LLM_MODEL` is unset
- **THEN** model is `gpt-4o-mini`; with `LLM_PROVIDER=gemini` and `GEMINI_API_KEY`, model is `gemini-3.5-flash-lite`

#### Scenario: Model follows the provider's list

- **WHEN** `LLM_PROVIDER=openai`, `OPENAI_API_KEY` is set, `OPENAI_MODELS=gpt-6.2-sol,gpt-4o-mini` and `LLM_MODEL` is unset
- **THEN** model is `gpt-6.2-sol`

#### Scenario: Explicit model wins

- **WHEN** `LLM_MODEL=claude-sonnet-4-5` is set
- **THEN** model is `claude-sonnet-4-5` regardless of the provider default and list

### Requirement: Value validation

`LLM_PROVIDER` SHALL accept only `anthropic`, `openai` or `gemini`. `LOG_LEVEL` SHALL accept only `DEBUG`, `INFO`, `WARNING`, `ERROR` or `CRITICAL`. The API key of the selected provider SHALL be required (`ANTHROPIC_API_KEY`, `OPENAI_API_KEY` or `GEMINI_API_KEY`). An explicitly set `LLM_MODEL` that clearly belongs to another provider SHALL be rejected: a model matching another provider's pattern (`claude-`, `gpt-` or `o<digit>`, `gemini-`). Model names that match no pattern SHALL be accepted. Any violation SHALL raise a validation error that names the offending variable.

#### Scenario: Unknown provider

- **WHEN** `LLM_PROVIDER=mistral`
- **THEN** loading the settings fails with an error mentioning `LLM_PROVIDER`

#### Scenario: Gemini selected

- **WHEN** `LLM_PROVIDER=gemini` and `GEMINI_API_KEY` is set
- **THEN** settings load with model `gemini-3.5-flash-lite`; without `GEMINI_API_KEY`, loading fails with an error mentioning `GEMINI_API_KEY`

#### Scenario: Missing key for the selected provider

- **WHEN** `ANTHROPIC_API_KEY` is unset and `LLM_PROVIDER` is unset (defaults to `anthropic`)
- **THEN** loading the settings fails with an error mentioning `ANTHROPIC_API_KEY`

#### Scenario: Key of the other provider not required

- **WHEN** `LLM_PROVIDER=anthropic`, `ANTHROPIC_API_KEY` is set and `OPENAI_API_KEY` and `GEMINI_API_KEY` are unset
- **THEN** settings load successfully

#### Scenario: Model from the other provider

- **WHEN** `LLM_PROVIDER=openai`, `OPENAI_API_KEY` is set and `LLM_MODEL=claude-haiku-4-5` (or `gemini-4-carbon`)
- **THEN** loading the settings fails with an error mentioning `LLM_MODEL` and `LLM_PROVIDER`

#### Scenario: Unrecognized model name accepted

- **WHEN** `LLM_PROVIDER=openai`, `OPENAI_API_KEY` is set and `LLM_MODEL=my-custom-model`
- **THEN** settings load successfully

### Requirement: Secrets are not exposed

API keys SHALL never appear in source code. They SHALL be stored as secret values that are masked when the settings object is printed, logged or serialized.

#### Scenario: Printing the settings

- **WHEN** the settings object is converted to a string or its `repr` is logged
- **THEN** the output does not contain the API key values

#### Scenario: No keys in tracked files

- **WHEN** the tracked files of the repository are searched for API key values
- **THEN** no real key is found, and `.env.example` contains only empty values

### Requirement: Lazy, cached access

The settings SHALL be obtained through a `get_settings()` function that builds the instance on first call and returns the same instance afterwards. Importing `app.config` SHALL NOT read or validate the environment.

#### Scenario: Import without configuration

- **WHEN** `app.config` is imported in an environment with no `.env` and no variables set
- **THEN** the import succeeds

#### Scenario: Same instance

- **WHEN** `get_settings()` is called twice
- **THEN** both calls return the same object

### Requirement: Environment template and ignored secrets file

The repository SHALL contain a committed `.env.example` listing every setting with an empty value:

- the API keys `ANTHROPIC_API_KEY`, `OPENAI_API_KEY` and `GEMINI_API_KEY`;
- `LLM_PROVIDER`, `LLM_MODEL` and `LLM_PROVIDERS`;
- the model lists `ANTHROPIC_MODELS`, `OPENAI_MODELS` and `GEMINI_MODELS`;
- `APP_ENV`, `LOG_LEVEL` and `CORS_ALLOWED_ORIGINS`;
- `REDIS_URL`, `REDIS_USERNAME`, `REDIS_PASSWORD` and `CACHE_TTL_SECONDS`;
- the chat's `ESTIMATOR_API_BASE_URL`.

`.env` SHALL be listed in `.gitignore`.

#### Scenario: Template is complete

- **WHEN** `.env.example` is read
- **THEN** it defines exactly the variables above, each with an empty value

#### Scenario: .env is ignored

- **WHEN** `git check-ignore .env` is run
- **THEN** it reports `.env` as ignored

### Requirement: Cache settings

The settings SHALL include:

- `REDIS_URL`: the Redis connection URL for the response cache (`redis://` or `rediss://`), with host, port and optionally the database number. Empty or unset means the cache is off (the default).
- `REDIS_USERNAME`: the Redis ACL user. Optional; empty means Redis's `default` user.
- `REDIS_PASSWORD`: the Redis password. Optional; empty means no authentication. A secret.
- `CACHE_TTL_SECONDS`: the lifetime of a cached entry, a positive integer, default `86400` (24 hours).

`REDIS_URL` SHALL NOT carry credentials: a URL with a user or password part SHALL be a configuration error whose message points to `REDIS_USERNAME` and `REDIS_PASSWORD`, without echoing the URL. `REDIS_USERNAME` without `REDIS_PASSWORD` SHALL be a configuration error. Other invalid values (another URL scheme, a TTL that is not a positive integer) SHALL be configuration errors reported by field name without the value.

`REDIS_PASSWORD` SHALL NOT appear in logs, error messages, `/health` or the page. The connection details (`REDIS_URL`, `REDIS_USERNAME`) SHALL NOT be logged either. `.env.example` SHALL list the four variables with empty values and a comment.

#### Scenario: Cache off by default

- **WHEN** `REDIS_URL` is unset or empty
- **THEN** the settings load with the cache off and `CACHE_TTL_SECONDS` 86400

#### Scenario: Credentials in their own variables

- **WHEN** `REDIS_URL=redis://localhost:6379`, `REDIS_USERNAME=estimador` and `REDIS_PASSWORD` are set
- **THEN** the settings load, and the cache client authenticates as `estimador` with that password

#### Scenario: Credentials inside the URL

- **WHEN** `REDIS_URL=redis://estimador:secret@localhost:6379`
- **THEN** loading the settings fails with an error naming `redis_url` and pointing to `REDIS_USERNAME` and `REDIS_PASSWORD`, and the error does not contain `secret`

#### Scenario: User without a password

- **WHEN** `REDIS_USERNAME` is set and `REDIS_PASSWORD` is empty
- **THEN** loading the settings fails with an error naming `redis_password`

#### Scenario: Invalid URL

- **WHEN** `REDIS_URL=http://localhost:6379`
- **THEN** loading the settings fails with an error naming `redis_url`, without the value

#### Scenario: Invalid TTL

- **WHEN** `CACHE_TTL_SECONDS=0`
- **THEN** loading the settings fails with an error naming `cache_ttl_seconds`

### Requirement: Provider order

The settings SHALL include `LLM_PROVIDERS`: the providers in fallback order, comma-separated (for example `anthropic,openai,gemini`), spaces around names ignored. Empty or unset means only `LLM_PROVIDER`, with no fallback (the default).

When set:

- every name SHALL be a registered provider (`anthropic`, `openai` or `gemini`);
- no name SHALL appear twice;
- `LLM_PROVIDER` SHALL be in the list;
- every listed provider's API key SHALL be set.

Each provider uses its default model: `LLM_MODEL` for `LLM_PROVIDER`, the first entry of its model list (or its catalog default when the list is empty) for the others.

Each broken rule SHALL be a configuration error that names the variable (`llm_providers`, or the missing `<PROVIDER>_API_KEY`), never a value. `.env.example` SHALL list `LLM_PROVIDERS` with an empty value and a comment.

#### Scenario: No list by default

- **WHEN** `LLM_PROVIDERS` is not set
- **THEN** the settings load with no fallback

#### Scenario: Ordered list

- **WHEN** `LLM_PROVIDER=anthropic`, `LLM_PROVIDERS=anthropic, openai, gemini` and the three keys are set
- **THEN** the provider order is `anthropic`, `openai`, `gemini`

#### Scenario: Primary not in the list

- **WHEN** `LLM_PROVIDER=anthropic` and `LLM_PROVIDERS=openai`
- **THEN** loading the settings fails with an error naming `llm_providers`

#### Scenario: Unknown or repeated provider

- **WHEN** `LLM_PROVIDERS=anthropic,mistral` or `LLM_PROVIDERS=anthropic,anthropic`
- **THEN** loading the settings fails with an error naming `llm_providers`

#### Scenario: Listed provider without a key

- **WHEN** `LLM_PROVIDERS=anthropic,gemini` and `GEMINI_API_KEY` is not set
- **THEN** loading the settings fails with an error naming `GEMINI_API_KEY`

### Requirement: Model lists per provider

The settings SHALL include `ANTHROPIC_MODELS`, `OPENAI_MODELS` and `GEMINI_MODELS`: the models offered for each provider, comma-separated, spaces around names ignored, repeated names kept once.

When a list is set:

- every entry SHALL be a catalog model of that provider. Otherwise loading the settings fails with an error naming the variable and the entry, for example `anthropic_models: 'gpt-6-luna' is not an anthropic model in the catalog`;
- its first entry SHALL be the provider's default model, unless `LLM_MODEL` sets the configured provider's default;
- the list, in its order, is what the provider offers: the models a request may name for it, and the models `/config` and the chat show.

When a list is empty or unset, the provider offers all of its catalog models, in catalog order with the catalog default first, and its default model is the catalog default (`DEFAULT_MODELS`). A list SHALL NOT require that provider's API key: models of a provider without a key are simply never used. `.env.example` SHALL list the three variables with empty values and a comment.

#### Scenario: List sets default and order

- **WHEN** `ANTHROPIC_MODELS=claude-sonnet-5-5, claude-haiku-4-5` and `LLM_MODEL` is unset
- **THEN** the Anthropic default model is `claude-sonnet-5-5` and the Anthropic models offered are `claude-sonnet-5-5`, `claude-haiku-4-5`

#### Scenario: Unknown or foreign model in a list

- **WHEN** `OPENAI_MODELS=gpt-6-luna,claude-haiku-4-5` or `GEMINI_MODELS=gemini-9-ultra`
- **THEN** loading the settings fails with an error naming the variable and the offending entry, never an API key

#### Scenario: Empty list offers the catalog

- **WHEN** `GEMINI_MODELS` is unset
- **THEN** Gemini offers its five catalog models with `gemini-3.5-flash-lite` first

#### Scenario: LLM_MODEL overrides the list's default

- **WHEN** `LLM_PROVIDER=anthropic`, `ANTHROPIC_MODELS=claude-haiku-4-5,claude-opus-5-5` and `LLM_MODEL=claude-opus-5-5`
- **THEN** the Anthropic default model is `claude-opus-5-5`, offered first, followed by `claude-haiku-4-5`
