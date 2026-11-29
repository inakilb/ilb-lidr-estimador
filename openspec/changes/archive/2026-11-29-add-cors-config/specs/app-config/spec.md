# Spec

## MODIFIED Requirements

### Requirement: Settings loaded from environment and .env

`app/config.py` SHALL define a Pydantic `BaseSettings` class that reads `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `LLM_PROVIDER`, `LLM_MODEL`, `APP_ENV`, `LOG_LEVEL` and `CORS_ALLOWED_ORIGINS` from process environment variables and from a `.env` file at the repository root. Process environment variables SHALL take precedence over `.env`. Variable names SHALL be case-insensitive, and unknown variables SHALL be ignored.

#### Scenario: Values read from .env

- **WHEN** `.env` contains `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY=sk-test`
- **THEN** the settings expose provider `anthropic` and that API key

#### Scenario: Environment overrides .env

- **WHEN** `.env` contains `LOG_LEVEL=DEBUG` and the process environment has `LOG_LEVEL=INFO`
- **THEN** the settings expose log level `INFO`

### Requirement: Environment template and ignored secrets file

The repository SHALL contain a committed `.env.example` listing all seven variables with empty values. `.env` SHALL be listed in `.gitignore`.

#### Scenario: Template is complete

- **WHEN** `.env.example` is read
- **THEN** it defines `OPENAI_API_KEY`, `ANTHROPIC_API_KEY`, `LLM_PROVIDER`, `LLM_MODEL`, `APP_ENV`, `LOG_LEVEL` and `CORS_ALLOWED_ORIGINS`, each with an empty value

#### Scenario: .env is ignored

- **WHEN** `git check-ignore .env` is run
- **THEN** it reports `.env` as ignored
