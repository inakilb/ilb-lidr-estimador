# Spec

## MODIFIED Requirements

### Requirement: Compose for local development

The repository root SHALL contain a `docker-compose.yml` that builds the image, maps port 8000, loads variables from `.env` with `env_file`, bind-mounts `app/` and runs uvicorn with `--reload`, and uses the same health check. It SHALL also run a `redis` service:

- image `redis:8.12-alpine`;
- a named data volume;
- port 6379 published on `127.0.0.1` only, so a chat running on the host can share the cache and other machines cannot reach it;
- authentication from `REDIS_USERNAME` and `REDIS_PASSWORD`, passed to the service from `.env` by name, without the other `.env` variables:
  - both set: Redis's `default` user is disabled, and a user with that name and password is created, allowed only the commands the cache needs on keys under `estimation:`;
  - only the password set: the `default` user requires that password;
  - neither set: no authentication;
- the password SHALL NOT appear in the server's command line or in `docker-compose.yml`;
- a health check that pings with the same credentials.

The compose file SHALL set `REDIS_URL=redis://redis:6379` for the API service, which reads the credentials from `.env`. The API service SHALL be ordered after Redis (`depends_on`) without waiting for it to be healthy, since the API works without the cache.

#### Scenario: Start with Compose

- **WHEN** `docker compose up --build` runs with a valid `.env`
- **THEN** the service answers on `http://localhost:8000`, with `/health` `ok`, `cache` `ok`, and Swagger at `/docs`

#### Scenario: Restricted user

- **WHEN** `REDIS_USERNAME` and `REDIS_PASSWORD` are set and Compose is running
- **THEN** the cache works for the API, a connection without credentials is refused, and the user cannot run commands outside the cache's needs (for example `FLUSHALL` or `CONFIG`)

#### Scenario: Cache shared with the chat

- **WHEN** Compose is running and the chat runs on the host with `REDIS_URL=redis://localhost:6379` and the same credentials
- **THEN** a transcription estimated in the chat is a cache hit in the API with the same options, and vice versa
