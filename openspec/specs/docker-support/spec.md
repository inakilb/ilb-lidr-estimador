# Spec

## Purpose

Defines how the service runs in Docker: the multi-stage image built from `uv.lock` (non-root, no secrets), its health check that requires `/health` to report `ok`, the build context rules, the Compose setup for local development, and the CI job that builds and checks the container.

## Requirements

### Requirement: Container image

The repository root SHALL contain a `Dockerfile` that builds a runnable image of the service:

- a multi-stage build, where the final stage contains the virtual environment and `app/` but not uv or the build tools;
- Python 3.11 (slim base image), matching `.python-version`;
- runtime dependencies installed from `uv.lock` with `uv sync --locked --no-default-groups --no-install-project`, so no dependency group (dev tools, the `ui` group with Streamlit) is installed, and a pinned uv image version;
- the process running as a non-root user;
- `uvicorn app.main:app` listening on `0.0.0.0:8000` as the default command.

The image SHALL NOT contain `.env` or any API key. Configuration SHALL come from environment variables at run time.

#### Scenario: Image builds from the lock

- **WHEN** `docker build .` runs at the repository root
- **THEN** the build succeeds, and it fails if `uv.lock` is out of date with `pyproject.toml`

#### Scenario: Runs as non-root

- **WHEN** the container starts
- **THEN** the server process does not run as root

#### Scenario: No secrets in the image

- **WHEN** the image filesystem is inspected
- **THEN** there is no `.env` file and no API key value in it

#### Scenario: Chat UI not in the image

- **WHEN** the image's Python environment is inspected
- **THEN** `streamlit` is not installed

### Requirement: Container health check

The image SHALL declare a `HEALTHCHECK` that requests `GET /health` using only the Python standard library, and that passes only when the response reports `status` `ok`.

#### Scenario: Healthy with a valid configuration

- **WHEN** the container runs with a valid configuration (for example `ANTHROPIC_API_KEY` set)
- **THEN** Docker reports the container as healthy

#### Scenario: Unhealthy with an invalid configuration

- **WHEN** the container runs without the selected provider's API key
- **THEN** the server still starts and answers `/health` with `degraded`, and Docker reports the container as unhealthy

### Requirement: Build context

The repository root SHALL contain a `.dockerignore` that excludes at least `.env`, `.git`, `.venv`, Python and tool caches, `tests/`, `_docs/` and `openspec/`.

#### Scenario: .env never sent to the build

- **WHEN** an image is built from a checkout that contains a `.env`
- **THEN** `.env` is not part of the build context

### Requirement: Compose for local development

The repository root SHALL contain a `docker-compose.yml` that builds the image, maps port 8000, loads variables from `.env` with `env_file`, bind-mounts `app/` and runs uvicorn with `--reload`, and uses the same health check.

#### Scenario: Start with Compose

- **WHEN** `docker compose up --build` runs with a valid `.env`
- **THEN** the service answers on `http://localhost:8000`, with `/health` `ok` and Swagger at `/docs`

### Requirement: Container checked in CI

The CI workflow SHALL include a job that builds the image, runs the container with dummy API keys, waits until Docker reports it healthy, and checks that `/health` returns `status` `ok` and `/docs` returns 200. The job SHALL make no LLM call and SHALL use no secrets.

#### Scenario: Broken image fails CI

- **WHEN** the image fails to build or the container never becomes healthy
- **THEN** the CI workflow fails
