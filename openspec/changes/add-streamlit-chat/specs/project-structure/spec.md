# Spec

## MODIFIED Requirements

### Requirement: Declared dependencies

`pyproject.toml` SHALL declare `fastapi`, `uvicorn[standard]`, `pydantic-settings`, `python-dotenv`, `streamlit` and at least one LLM SDK (`openai` or `anthropic`) as runtime dependencies, and `uv.lock` SHALL be in sync with it.

#### Scenario: Dependencies resolve from the lock

- **WHEN** `uv sync --locked` is run on a clean checkout
- **THEN** the command succeeds and installs all declared dependencies

#### Scenario: Streamlit available

- **WHEN** `uv run streamlit version` is run after `uv sync --locked`
- **THEN** it prints the installed Streamlit version
