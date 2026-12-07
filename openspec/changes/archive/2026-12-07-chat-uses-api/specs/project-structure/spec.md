# Spec

## MODIFIED Requirements

### Requirement: Declared dependencies

`pyproject.toml` SHALL declare these runtime dependencies, and `uv.lock` SHALL be in sync with it:

- `fastapi`, `uvicorn[standard]`, `pydantic-settings`, `python-dotenv`;
- `redis` (the response cache client);
- `litellm` (the single LLM call path);
- `sse-starlette` (the Server-Sent Events response of `POST /api/v1/estimate/stream`, which closes the stream when the client disconnects);
- `openai` (used by LiteLLM, and listed in the course setup).

`anthropic` SHALL NOT be declared: Anthropic is reached through LiteLLM.

Because LiteLLM was published compromised on PyPI in 2026 (1.82.7, 1.82.8, 1.107.0):

- `litellm` SHALL be pinned to one exact version;
- those versions SHALL be excluded with a uv constraint;
- uv SHALL ignore `litellm` releases younger than 7 days (`exclude-newer-package`), so an upgrade never picks a release published within the last week.

`fakeredis` SHALL be declared in the `dev` group, for the offline tests. The Streamlit chat UI's dependencies, `streamlit`, `markdown` (Python-Markdown, for the HTML reports) and `httpx` (its HTTP client of the API), SHALL be declared in a `ui` dependency group that is one of uv's `default-groups`, so `uv sync` installs them and `requirements.txt` (exported with `--no-dev`) includes them, while an install without default groups (the Docker image) leaves them out. `requirements.txt` SHALL be exported with hashes, so `pip install -r requirements.txt` verifies every package.

#### Scenario: Dependencies resolve from the lock

- **WHEN** `uv sync --locked` is run on a clean checkout
- **THEN** the command succeeds and installs all declared dependencies, LiteLLM, sse-starlette, Streamlit, Markdown and Redis included

#### Scenario: Streamlit available

- **WHEN** `uv run streamlit version` is run after `uv sync --locked`
- **THEN** it prints the installed Streamlit version

#### Scenario: pip users get the UI and the cache client

- **WHEN** `requirements.txt` is read
- **THEN** it pins `litellm`, `sse-starlette`, `streamlit`, `markdown` and `redis` with hashes, and not `fakeredis` or `anthropic`

#### Scenario: LiteLLM pinned safely

- **WHEN** `pyproject.toml` is read
- **THEN** `litellm` is pinned with `==` to a version that is not 1.82.7, 1.82.8 or 1.107.0, the constraint excludes those versions, and `exclude-newer-package` holds `litellm` back by 7 days

#### Scenario: Chat client dependency declared

- **WHEN** `pyproject.toml` is read
- **THEN** the `ui` group declares `httpx`
