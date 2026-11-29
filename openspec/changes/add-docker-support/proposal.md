# Proposal

## Why

The course's reference branch (`session_2`) is Docker-first: `docker compose up --build` runs the estimator with no local Python. Our branch only runs with `uv run uvicorn`, so it lacks something the course expects, and it can't run anywhere uv isn't installed. This is the first improvement from the branch comparison, delivered as its own change.

## What Changes

- **`Dockerfile` at the repository root**, adapted from `session_2`:
  - **Multi-stage build:** the builder stage installs the locked runtime dependencies with uv; the runtime stage copies only the virtual environment and `app/`.
  - **Non-root user**, plus `PYTHONUNBUFFERED` and `PYTHONDONTWRITEBYTECODE`.
  - **A `HEALTHCHECK` that uses only the Python standard library**, since curl isn't in slim images.
  - **Improvements over `session_2`:**
    - the uv image is pinned (`ghcr.io/astral-sh/uv:0.13.8`) instead of `:latest`;
    - `uv sync --locked`, so the build fails if `uv.lock` is stale;
    - the health check requires `"status": "ok"`, so a misconfigured container shows as *unhealthy*. Our `/health` always answers 200 and reports a broken configuration as `degraded`.
- **`.dockerignore`:** keeps `.env`, `.git`, `.venv`, caches, tests, docs and course notes out of the build context. Secrets are never baked into the image.
- **`docker-compose.yml` for local development:**
  - reads `.env` with `env_file` (configuration comes from the environment, never from a file inside the image);
  - maps port 8000;
  - bind-mounts `app/` and runs with `--reload`, as in `session_2`;
  - has the same health check.
- **CI:** a new `docker` job in `.github/workflows/ci.yml` builds the image, runs the container with dummy keys, waits for Docker to report it *healthy*, and checks `/health` and `/docs`. No LLM call and no secrets.
- **Tests:** `tests/test_docker.py` checks the Docker files without needing Docker: a non-root user, a health check, the locked sync, no `.env` copied into the image, and `.env` excluded from the build context.
- **Docs:** a "Docker" section in README.md (Spanish) and Docker commands in CLAUDE.md. `uv run uvicorn` remains the main local workflow; Docker is an alternative.

## Capabilities

### New Capabilities

- `docker-support`: the container image, the build context rules, the Compose setup for development, and the CI job that builds and checks the container.

### Modified Capabilities

<!-- none: the ci-pipeline requirements still hold; the docker job is an addition covered by the new capability -->

## Impact

- New files: `Dockerfile`, `.dockerignore`, `docker-compose.yml`, `tests/test_docker.py`.
- Changed: `.github/workflows/ci.yml` (new job), README.md, CLAUDE.md.
- No application code changes and no new Python dependencies.
- Verification runs a real local build and container (Docker Engine 29.9.3, Compose v5.7.1). No LLM calls.
