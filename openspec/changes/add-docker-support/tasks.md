# Tasks

## 1. Docker files

- [ ] 1.1 Create `Dockerfile` at the root: builder stage (`python:3.11-slim`, uv `0.13.8` copied from its image, `uv sync --locked --no-dev --no-install-project`) and runtime stage (non-root user, the virtual environment and `app/`, `PATH` and Python environment variables, `EXPOSE 8000`, a `HEALTHCHECK` requiring `status == "ok"`, uvicorn `CMD`), keeping `session_2`'s explanatory comments
- [ ] 1.2 Create `.dockerignore` (`session_2`'s list plus `_docs/`, `openspec/`, `.github/`, `.claude/`, `transcripciones/`, `requirements.txt`, `CLAUDE.md`)
- [ ] 1.3 Create `docker-compose.yml`: service `estimator`, build `.`, port 8000, `env_file: .env`, bind mount `./app`, uvicorn `--reload` command, `restart: unless-stopped`, the same health check, and comments for production use

## 2. Tests

- [ ] 2.1 Create `tests/test_docker.py` with text checks of the Dockerfile (pinned uv, `--locked`, non-root `USER` before `CMD`, a health check on `status`, no `.env` copied), `.dockerignore` (`.env`, `.git`, `.venv`, `tests`) and `docker-compose.yml` (`env_file`, port 8000, health check)
- [ ] 2.2 Run `uv run pytest`: everything passes

## 3. CI

- [ ] 3.1 Add the `docker` job to `.github/workflows/ci.yml`: build, run with dummy keys and `--health-interval 5s`, wait for `healthy` (60 s), `curl` `/health` (`ok`) and `/docs` (200), `docker logs` on failure, always remove the container
- [ ] 3.2 Validate the workflow YAML

## 4. Local verification

- [ ] 4.1 `docker build`: succeeds. Report the image size, and confirm there is no `.env` or key in the image and that the user is not root
- [ ] 4.2 Run with a dummy key: Docker reports *healthy*, `/health` `ok`, `/docs` 200, `vacia.json` 422
- [ ] 4.3 Run without a key: the server starts, `/health` returns `degraded`, and Docker reports *unhealthy*
- [ ] 4.4 `docker compose up --build` with the real `.env`: `/health` `ok`; then `docker compose down`
- [ ] 4.5 Run the CI `docker` job's commands locally, and clean up the containers and images created for testing

## 5. Documentation

- [ ] 5.1 README (Spanish): a "Docker" section (requirements, `cp .env.example .env`, `docker compose up --build`, `docker run --env-file .env`, what the health check means, development versus production), and `Dockerfile`, `docker-compose.yml` and `.dockerignore` in "Estructura"
- [ ] 5.2 CLAUDE.md: Docker commands under Commands, and the files in the architecture block (marked as extra)
