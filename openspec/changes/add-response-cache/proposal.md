# Proposal

## Why

Every estimation is a paid LLM call of about 8 seconds, even when the same transcription is sent again with the same options: from the chat, from the API, or after comparing options. The course's live session adds an exact-match Redis response cache for this (`session_3`). Its streaming path stores zero tokens and cost, and later calls return those zeros. This change brings the idea to this project with honest accounting:

- one cache shared by the API and the chat;
- off unless Redis is configured;
- a per-request way to bypass it.

The prompt cache the service already uses makes the prompt cheaper. This cache avoids the call.

## What Changes

- **Exact-match response cache in the service**, used by `generate_estimation()` and `stream_estimation()` alike, so the API and the chat share it.
  - **Key**: `estimation:v1:` plus a SHA-256 of everything that changes the request: system prompt text (so `use_examples`), user message, provider, model, the model's request options and `max_tokens`.
  - **Not in the key**: `evaluate`. The stored estimation is evaluated again on each hit when asked (deterministic, about 0.05 ms), so one entry serves both values and scores follow the current rules.
  - **Stored value**: the estimation, provider, model, `use_examples`, the four token counts, the cost, `llm_duration_ms`, `first_token_ms` and `cached_at`. Never the transcription; the key is only a hash.
  - **TTL**: 24 hours by default.
  - **Never stored**: incomplete estimations, failed calls and cancelled streams. Refusals (`is_estimation: false`) are stored, since they are a valid answer to that input.
- **Per-request option `use_cache`** (default `true`), in the API and as a sidebar switch in the chat. With `false`, the LLM is always called, and the fresh result **overwrites** the entry with the same key.
- **Cache status on every result**: `hit`, `miss`, `bypass`, `disabled` or `unavailable`.
  - On a **hit**, this request costs nothing: usage and cost are 0, and no LLM time is reported. A `saved` block reports the original call's usage, cost, timing and `cached_at`.
  - On a miss or bypass, usage and cost are the real ones. The prompt cache stays visible in `cache_read_input_tokens`.
  - So a response cache hit, a prompt cache hit and a full-price call are always distinguishable, in the API response, the logs, the chat and the reports.
- **Off by default.** An empty `REDIS_URL` means no cache: tests, CI and the plain Docker image need no Redis. `CACHE_TTL_SECONDS` sets the TTL.
- **Credentials in their own variables.**
  - `REDIS_USERNAME` and `REDIS_PASSWORD` hold the credentials. `REDIS_URL` holds only scheme, host, port and database; a URL with credentials in it is rejected with a message pointing to the two variables.
  - The password is a secret: it never appears in logs, errors or `/health`.
  - The same variables configure the Compose Redis server, so the API, the chat and the server always agree.
- **Fails open.** If Redis is unreachable, estimations still work: the result says `unavailable`, `cache_unavailable` is logged, and nothing is stored.
- **`GET /health`** gains `cache`: `ok`, `unavailable` or `disabled`. `status` stays `ok` when the cache is down, because the service still works.
- **Streaming hit**: the stored text arrives as one chunk, and the chat shows a "desde caché" note.
- **Chat**:
  - a "Usar caché" switch in "Opciones";
  - the metrics section shows a hit as 0 $ with the saved cost and the original date;
  - the reports show the cache status and the saved cost, with a "Caché" column in the comparison.
- **Docker Compose** adds a `redis:8.12-alpine` service (Redis 8.12, the current stable release):
  - named volume and health check;
  - port 6379 published on `127.0.0.1` only, so a local Streamlit can use it;
  - authentication from `REDIS_USERNAME` and `REDIS_PASSWORD`: a restricted ACL user when both are set, a password for the default user when only the password is set, no authentication when neither is set;
  - `REDIS_URL` set for the API.

  The API starts without waiting for Redis to be healthy.
- **Logs**:
  - `cache_hit` with provider, model and saved cost;
  - `cache_miss`, `cache_stored`, `cache_unavailable`;
  - each with a short key prefix only;
  - `estimation_generated` gains `response_cache` (the status).
- **Dependencies**: `redis` at runtime (the API uses it); `fakeredis` in `dev` for the offline tests. `requirements.txt` re-exported.
- **Docs**: README (Caché de respuestas: how to turn it on, statuses, how to flush) and CLAUDE.md.

Out of scope:

- semantic cache (the course's `session_4_live`, which needs Redis Stack and embeddings);
- caching failed calls;
- any cache admin endpoint (flushing is documented with `redis-cli`);
- the CI live job using Redis.

## Capabilities

### New Capabilities

- `response-cache`: key composition, stored value, TTL, statuses, hit accounting, bypass and overwrite, fail-open behaviour, what is never stored, streaming hits, the cache client and its settings.

### Modified Capabilities

- `request-options`: "Optional request parameters" gains `use_cache`.
- `llm-estimation-service`: "Estimation result" gains the cache status and the saved call; usage, cost and LLM time on a hit.
- `estimate-endpoint`: "Response schema" gains the `cache` object.
- `fastapi-app`: "Health endpoint" gains `cache`.
- `app-config`: new requirement "Cache settings" (`REDIS_URL`, `REDIS_USERNAME`, `REDIS_PASSWORD`, `CACHE_TTL_SECONDS`).
- `structured-logging`: new requirement "Response cache events".
- `docker-support`: "Compose for local development" adds the Redis service.
- `project-structure`: "Declared dependencies" adds `redis` and `fakeredis`.
- `streamlit-chat`: "Estimation options" gains the cache switch; new requirement "Cached answers in the chat".
- `estimation-report`: new requirement "Cache status in reports".

## Impact

- New: `app/services/cache.py`, `tests/test_cache.py`.
- Changed:
  - `app/services/llm_service.py`, `app/config.py`, `app/schemas/estimation.py`, `app/routers/estimations.py`, `app/main.py`;
  - `streamlit_app.py`, `app/report.py`;
  - `docker-compose.yml`, `.env.example`;
  - `pyproject.toml`, `uv.lock`, `requirements.txt`;
  - tests for each touched module;
  - README.md, CLAUDE.md.
- API: two additive response fields (`cache` in the estimation response and in `/health`) and one optional request field. Requests and responses stay compatible.
- Runtime: with `REDIS_URL` empty, behaviour is the same as today, except for `cache: {"status": "disabled"}` in responses.
- Cost: lower whenever a request repeats. No extra LLM call.
