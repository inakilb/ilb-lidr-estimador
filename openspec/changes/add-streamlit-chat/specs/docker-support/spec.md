# Spec

## MODIFIED Requirements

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
