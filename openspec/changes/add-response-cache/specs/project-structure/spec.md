# Spec

## MODIFIED Requirements

### Requirement: Declared dependencies

`pyproject.toml` SHALL declare `fastapi`, `uvicorn[standard]`, `pydantic-settings`, `python-dotenv`, `redis` (the response cache client) and at least one LLM SDK (`openai` or `anthropic`) as runtime dependencies, and `uv.lock` SHALL be in sync with it. `fakeredis` SHALL be declared in the `dev` group, for the offline tests. The Streamlit chat UI's dependencies, `streamlit` and `markdown` (Python-Markdown, for the HTML reports), SHALL be declared in a `ui` dependency group that is one of uv's `default-groups`, so `uv sync` installs them and `requirements.txt` (exported with `--no-dev`) includes them, while an install without default groups (the Docker image) leaves them out.

#### Scenario: Dependencies resolve from the lock

- **WHEN** `uv sync --locked` is run on a clean checkout
- **THEN** the command succeeds and installs all declared dependencies, Streamlit, Markdown and Redis included

#### Scenario: Streamlit available

- **WHEN** `uv run streamlit version` is run after `uv sync --locked`
- **THEN** it prints the installed Streamlit version

#### Scenario: pip users get the UI and the cache client

- **WHEN** `requirements.txt` is read
- **THEN** it pins `streamlit`, `markdown` and `redis`, and not `fakeredis`
