# =============================================================================
# Stage 1 — Builder
# =============================================================================
# We use a multi-stage build so that build tools (uv, caches) stay out of the
# final image, keeping it small and reducing the attack surface.
FROM python:3.11-slim AS builder

# Install uv — a fast Python package manager written in Rust.
# Copying the static binary from the official image is the fastest method.
# The version is pinned (same as local and CI) so builds don't change silently.
COPY --from=ghcr.io/astral-sh/uv:0.13.8 /uv /uvx /bin/

WORKDIR /app

# Copy dependency manifests first. Docker caches each layer, so dependencies
# are only reinstalled when pyproject.toml or uv.lock actually change.
COPY pyproject.toml uv.lock ./

# Install the API's runtime dependencies only: no dependency groups (dev tools,
# and the Streamlit chat UI, which the image does not run).
# --locked fails the build if uv.lock is out of date with pyproject.toml.
# --no-install-project skips installing the project itself: it has no build
# backend, and app/ is copied as source in the runtime stage.
RUN uv sync --locked --no-default-groups --no-install-project


# =============================================================================
# Stage 2 — Runtime
# =============================================================================
# Start from a clean slim image — no uv, no build caches. Only the virtual
# environment is carried over from the builder stage.
FROM python:3.11-slim AS runtime

# Never run containers as root. Create a dedicated user and group so the
# process has minimal filesystem and OS-level privileges.
RUN groupadd --system appgroup && \
    useradd --system --gid appgroup --create-home appuser

WORKDIR /app

# Bring in the pre-built virtual environment from the builder stage.
COPY --from=builder /app/.venv /app/.venv

# Copy application source code. Configuration (API keys, provider, model) is
# NOT baked into the image: it comes from environment variables at run time
# (docker run --env-file .env, or env_file in docker-compose.yml).
COPY app/ /app/app/

# Ensure the non-root user owns everything it needs to run.
RUN chown -R appuser:appgroup /app

# Put the virtual environment's bin directory first on PATH so `python` and
# `uvicorn` resolve to the versions installed inside the venv.
ENV PATH="/app/.venv/bin:$PATH"
# Print logs immediately instead of buffering — critical for container logging.
ENV PYTHONUNBUFFERED=1
# Don't generate .pyc files at runtime; they add no value inside a container.
ENV PYTHONDONTWRITEBYTECODE=1

# Switch to the non-root user for all subsequent commands and at runtime.
USER appuser

EXPOSE 8000

# Docker-native health check, using only the standard library (no curl in slim
# images). /health always answers 200 and reports "ok" or "degraded"; this probe
# is stricter and passes only on "ok", so a container whose configuration is
# invalid (e.g. missing API key) is reported as unhealthy.
HEALTHCHECK --interval=30s --timeout=5s --start-period=10s --retries=3 \
    CMD ["python", "-c", "import json, urllib.request; body = json.load(urllib.request.urlopen('http://localhost:8000/health', timeout=4)); raise SystemExit(0 if body.get('status') == 'ok' else 1)"]

CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
