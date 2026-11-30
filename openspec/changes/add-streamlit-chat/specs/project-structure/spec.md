# Spec

## MODIFIED Requirements

### Requirement: Declared dependencies

`pyproject.toml` SHALL declare `fastapi`, `uvicorn[standard]`, `pydantic-settings`, `python-dotenv` and at least one LLM SDK (`openai` or `anthropic`) as runtime dependencies, and `uv.lock` SHALL be in sync with it. The Streamlit chat UI's dependency, `streamlit`, SHALL be declared in a `ui` dependency group that is one of uv's `default-groups`, so `uv sync` installs it and `requirements.txt` (exported with `--no-dev`) includes it, while an install without default groups (the Docker image) leaves it out.

#### Scenario: Dependencies resolve from the lock

- **WHEN** `uv sync --locked` is run on a clean checkout
- **THEN** the command succeeds and installs all declared dependencies, Streamlit included

#### Scenario: Streamlit available

- **WHEN** `uv run streamlit version` is run after `uv sync --locked`
- **THEN** it prints the installed Streamlit version

#### Scenario: pip users get the UI

- **WHEN** `requirements.txt` is read
- **THEN** it pins `streamlit`
