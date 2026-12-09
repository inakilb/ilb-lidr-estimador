# Spec

## Purpose

Defines the required repository layout, package files, dependency set and startup contract of the CAG estimator service. The course reviewers check this layout, and every later capability builds on it.

## Requirements

### Requirement: Required package layout

The repository SHALL contain the application packages and modules at these exact paths: `app/__init__.py`, `app/main.py`, `app/config.py`, `app/routers/__init__.py`, `app/routers/estimations.py`, `app/services/__init__.py`, `app/services/llm_service.py`, and, for the session 4 prompt templates, `app/prompts/__init__.py`, `app/prompts/loader.py`, `app/prompts/estimation/v1/system.j2`, `app/prompts/estimation/v1/user.j2` and `app/prompts/estimation/v1/examples.j2`. The session 2 module `app/context/examples.py` and its package SHALL NOT exist: the examples live in `examples.j2`, as in the course's session 4.

#### Scenario: All required files exist

- **WHEN** the repository tree is listed from the root
- **THEN** every path above exists as a regular file, and `app/context/` does not exist

#### Scenario: Every package is importable

- **WHEN** `app.config`, `app.routers.estimations`, `app.services.llm_service` and `app.prompts.loader` are imported from the repository root with `uv run python`
- **THEN** each import succeeds without errors

### Requirement: Project metadata and tooling files

The repository root SHALL contain `pyproject.toml`, `uv.lock`, `.gitignore` and `README.md`. `pyproject.toml` SHALL require Python 3.11 or newer.

#### Scenario: Root files present

- **WHEN** the repository root is listed
- **THEN** `pyproject.toml`, `uv.lock`, `.gitignore` and `README.md` are present

#### Scenario: Python version constraint

- **WHEN** `pyproject.toml` is read
- **THEN** `requires-python` is `>=3.11`

### Requirement: Declared dependencies

`pyproject.toml` SHALL declare these runtime dependencies, and `uv.lock` SHALL be in sync with it:

- `fastapi`, `uvicorn[standard]`, `pydantic-settings`, `python-dotenv`;
- `redis` (the response cache client);
- `litellm` (the single LLM call path);
- `sse-starlette` (the Server-Sent Events response of `POST /api/v1/estimate/stream`, which closes the stream when the client disconnects);
- `jinja2` (renders the versioned prompt templates);
- `openai` (used by LiteLLM, and listed in the course setup).

`anthropic` SHALL NOT be declared: Anthropic is reached through LiteLLM.

Because LiteLLM was published compromised on PyPI in 2026 (1.82.7, 1.82.8, 1.107.0):

- `litellm` SHALL be pinned to one exact version;
- those versions SHALL be excluded with a uv constraint;
- uv SHALL ignore `litellm` releases younger than 7 days (`exclude-newer-package`), so an upgrade never picks a release published within the last week.

`fakeredis` SHALL be declared in the `dev` group, for the offline tests. The Streamlit chat UI's dependencies, `streamlit`, `markdown` (Python-Markdown, for the HTML reports) and `httpx` (its HTTP client of the API), SHALL be declared in a `ui` dependency group that is one of uv's `default-groups`, so `uv sync` installs them and `requirements.txt` (exported with `--no-dev`) includes them, while an install without default groups (the Docker image) leaves them out. `requirements.txt` SHALL be exported with hashes, so `pip install -r requirements.txt` verifies every package.

#### Scenario: Dependencies resolve from the lock

- **WHEN** `uv sync --locked` is run on a clean checkout
- **THEN** the command succeeds and installs all declared dependencies, LiteLLM, sse-starlette, Jinja2, Streamlit, Markdown and Redis included

#### Scenario: Streamlit available

- **WHEN** `uv run streamlit version` is run after `uv sync --locked`
- **THEN** it prints the installed Streamlit version

#### Scenario: pip users get the UI and the cache client

- **WHEN** `requirements.txt` is read
- **THEN** it pins `litellm`, `sse-starlette`, `jinja2`, `streamlit`, `markdown` and `redis` with hashes, and not `fakeredis` or `anthropic`

#### Scenario: LiteLLM pinned safely

- **WHEN** `pyproject.toml` is read
- **THEN** `litellm` is pinned with `==` to a version that is not 1.82.7, 1.82.8 or 1.107.0, the constraint excludes those versions, and `exclude-newer-package` holds `litellm` back by 7 days

#### Scenario: Chat client dependency declared

- **WHEN** `pyproject.toml` is read
- **THEN** the `ui` group declares `httpx`

#### Scenario: Template engine declared

- **WHEN** `pyproject.toml` is read
- **THEN** `jinja2` is a runtime dependency, so the Docker image (installed without default groups) has it

### Requirement: Application starts

The FastAPI application SHALL be importable as `app.main:app` and SHALL start with `uv run uvicorn app.main:app`.

#### Scenario: Server boots

- **WHEN** `uv run uvicorn app.main:app` is started from the repository root
- **THEN** the server starts listening without import or startup errors
