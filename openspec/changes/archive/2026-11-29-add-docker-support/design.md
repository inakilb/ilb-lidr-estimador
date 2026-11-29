# Design

## Context

The course's `session_2` branch has a Docker setup in `estimator/`: a multi-stage `Dockerfile` with uv, a non-root user and a standard-library `HEALTHCHECK`; a development `docker-compose.yml` (env file, bind mount, `--reload`); and a `.dockerignore`. `session_2_live` leaves these files unchanged.

Our project differs from it in ways that matter here:

- It lives at the repository root, not in `estimator/`.
- `/health` always answers 200, reporting `ok` or `degraded`.
- The config reads `.env` relative to the working directory, and environment variables take precedence over it.
- `pyproject.toml` has a `dev` group (`pytest`) and no build backend.
- CI already exists (`.github/workflows/ci.yml`).

Locally: Docker Desktop with Docker Engine 29.9.3 and Compose v5.7.1 (connected to WSL), and uv 0.13.8.

## Goals / Non-Goals

**Goals:**

- `docker compose up --build` runs the service with only Docker installed.
- A small, non-root image with no secrets, built reproducibly from `uv.lock`.
- Docker's health status reflects whether the service is usable.
- CI proves the image builds and the container starts.

**Non-Goals:**

- Publishing the image to a registry, or deployment.
- A production compose file. The compose file is for development (bind mount, reload), as in `session_2`; the comments say how to run it for production.
- Changing the main workflow: `uv run uvicorn` stays the primary local path, and CLAUDE.md keeps it first.

## Decisions

- **Keep `session_2`'s structure and comments, adapted to the root layout.** The teaching assistant will recognize it, and its choices are sound: a multi-stage build, the uv binary copied from the official image, dependency manifests copied before the code for layer caching, a non-root user, `PYTHONUNBUFFERED` and `PYTHONDONTWRITEBYTECODE`, and the `PATH` pointing at the virtual environment.
- **Pin uv to `ghcr.io/astral-sh/uv:0.13.8`**, the version used locally and in CI. `:latest` makes builds change silently over time. Updating it is a one-line change.
- **`uv sync --locked --no-dev --no-install-project`.**
  - `--locked` turns a stale lock into a build error, instead of silently re-resolving as `session_2` does. It matches CI's `uv sync --locked`.
  - `--no-dev` leaves out pytest.
  - `--no-install-project` is right because the project has no build backend: `app/` is copied as source.
  - `COPY pyproject.toml uv.lock ./` without the `uv.lock*` glob, because the lock must exist.
- **Base images `python:3.11-slim`** for both stages, matching `.python-version`. The virtual environment created in the builder stage uses `/usr/local/bin/python3.11`, which exists at the same path in the runtime stage.
- **A health check that requires `status == "ok"`.**
  - The command is `python -c` with `urllib.request` and `json`. There is no curl in slim images.
  - The check fails, making the container *unhealthy*, when the body says `degraded`. Our `/health` is deliberately always 200 (a liveness signal, step 6). A Docker health check should instead answer "is this container usable", and a container without a valid API key isn't.
  - The interval, timeout, start period and retries are the same as in `session_2`.
- **No configuration baked into the image.**
  - `.dockerignore` excludes `.env`.
  - The `Dockerfile` sets no `ENV` for keys or provider.
  - Compose passes the variables with `env_file: .env`. Inside the container there's no `.env` file, and `pydantic-settings` reads the process environment.
  - For `docker run`, the README shows `--env-file .env`.
- **`.dockerignore`**, starting from `session_2`'s list (`.git`, `.env`, `.venv`, caches, editor folders, `README.md`, `tests`), plus our own: `_docs/`, `openspec/`, `.github/`, `.claude/`, `transcripciones/`, `requirements.txt`, `CLAUDE.md`. A smaller build context means faster builds and no accidental leaks.
- **Compose: development settings, as in `session_2`.**
  - service `estimator`, port `8000:8000`, `env_file: .env`, bind mount `./app:/app/app`, `command: uvicorn … --reload`, `restart: unless-stopped`, and the same health check.
  - `env_file` stays required, so `docker compose up` fails clearly if `.env` is missing. The README says to copy `.env.example` first. Compose v2.24+ (the local one is v5.7) supports `required: false`, which would start the container without `.env`; Docker would then mark it unhealthy because `/health` reports `degraded`. Failing at `up` is the clearer signal, so the file stays required.
  - No top-level `version:` key: Compose v2+ ignores it and warns that it is obsolete.
- **CI: a separate `docker` job**, in parallel with `test`:
  - `docker build -t estimador-cag:ci .`, then `docker run -d -p 8000:8000 -e ANTHROPIC_API_KEY=ci-dummy-key …`;
  - poll `docker inspect --format '{{.State.Health.Status}}'` until `healthy`, for up to 60 s. This tests the `HEALTHCHECK` itself;
  - then `curl` `/health` (`status: ok`) and `/docs` (200), print `docker logs` on failure, and always remove the container.
  - The health check's start period is 10 s and its interval 30 s, so the first probe happens after about 10 s at the earliest. The CI run passes `--health-interval 5s` to `docker run` to get there sooner, without changing the image.
  - Alternative: add these steps to the `test` job. Rejected, because a separate job runs in parallel and shows its own red or green.
- **`tests/test_docker.py`**: text checks of the Docker files, so `uv run pytest` catches regressions without Docker:
  - `USER` is set to a non-root user before `CMD`;
  - there's a `HEALTHCHECK` that checks `status`;
  - `uv sync --locked`;
  - a pinned uv image tag (not `latest`);
  - no `COPY` of `.env`;
  - `.dockerignore` lists `.env`, `.git`, `.venv` and `tests`;
  - compose has `env_file`, port 8000 and a health check.

  The real build and run are left to CI and the local verification.

## Risks / Trade-offs

- [Bind mount plus `--reload` in Compose is for development only] → Stated in comments and in the README, with the production alternative (`docker run` without the mount).
- [A stricter health check than `/health` itself might confuse readers] → The README explains it: `/health` reports, while the Docker health check judges usability.
- [`python:3.11-slim` moves with security patches] → Intended. The pinned uv and `uv.lock` keep the Python dependencies reproducible.
- [Docker in WSL with bind mounts: file watching can be slow] → Only affects reload in development. The image itself is unaffected.
- [Local and CI Docker versions differ] → Every feature used (multi-stage, `COPY --from` an image, `HEALTHCHECK`, `--health-interval`) has been supported for years, both by the local Docker 29.9 and by the GitHub runner's Docker.
