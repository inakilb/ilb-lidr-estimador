# Tasks

## 1. Dependencies and settings

- [x] 1.1 `uv add redis`, `uv add --dev fakeredis`, re-export `requirements.txt`; `tests/test_structure.py`: `redis` at runtime, `fakeredis` in `dev` and not in `requirements.txt`
- [x] 1.2 `Settings.redis_url: str | None` (scheme `redis://` / `rediss://`, no credentials in it, empty = off), `redis_username: str | None`, `redis_password: SecretStr | None` (required when a username is set) and `cache_ttl_seconds: PositiveInt = 86400`; `.env.example` entries; `conftest.py` clears the four variables; config tests (default off, credentials in the URL rejected without echoing them, user without password, invalid scheme and TTL, password never in errors)

## 2. Cache module (`app/services/cache.py`)

- [x] 2.1 `ResponseCache` protocol (`get`, `set`, `ping`), `CacheUnavailable`, `RedisResponseCache` (JSON values, `SETEX`, 0.5 s timeouts, Redis errors including authentication and ACL refusals, and OS errors → `CacheUnavailable`)
- [x] 2.2 `get_cache(settings)`: `None` without a URL; client built from the URL plus `username` and `password` arguments; one client per connection settings (`lru_cache`), cleared between tests
- [x] 2.3 `cache_key(...)`: `estimation:v1:` + SHA-256 of the canonical request payload (system prompt, user message, provider, model, request options, `max_tokens`)

## 3. Service integration (`app/services/llm_service.py`)

- [x] 3.1 `CachedCall` dataclass; `EstimationResult.cache_status` (default `disabled`) and `cache_saved`
- [x] 3.2 `use_cache` argument on `generate_estimation()` and `stream_estimation()`; lookup after `_prepare()` (eager for streams); hit result (zero usage and cost, `llm_duration_ms` None, evaluation run again when asked, saved record); miss and bypass store the entry after success; one failed operation at most per request
- [x] 3.3 Streaming: a hit yields one delta; a miss stores only after `yield from` completes (cancelled and failed streams never stored)
- [x] 3.4 Logs: `cache_hit`, `cache_miss`, `cache_stored` (`bypass`), `cache_unavailable` (`operation`, `error_type`), `key_prefix` only; `estimation_generated.response_cache`

## 4. API and health

- [x] 4.1 `EstimationRequest.use_cache`; `EstimationResponse.cache` (`status`, and on a hit `cached_at`, `saved_usage`, `saved_cost_usd`); router passes `use_cache`
- [x] 4.2 `/health`: `cache` `ok` / `unavailable` / `disabled` via `ping()`, `status` unaffected, no URL in the body

## 5. Docker

- [x] 5.1 `docker-compose.yml`: `redis:8.12-alpine` service (named volume, port `127.0.0.1:6379:6379`, restart policy, only `REDIS_USERNAME` and `REDIS_PASSWORD` passed by interpolation), start-up script writing the ACL file for the three modes (restricted user on `~estimation:*`, default user with password, no auth), health check with `REDISCLI_AUTH`; `REDIS_URL=redis://redis:6379` on the API, `depends_on` start order only
- [x] 5.2 Check the ACL command list with the real client against `redis:8.12-alpine`: cache get/set, ping, scan and del work; `FLUSHALL`, `CONFIG` and keys outside `estimation:*` are refused; no password in `docker inspect` or `ps`
- [x] 5.3 `tests/test_docker.py`: image tag, port bound to `127.0.0.1`, no `env_file` on the redis service, no password literal in the file, `REDIS_URL` override and `depends_on` on the API

## 6. Chat and reports

- [x] 6.1 "Usar caché" toggle (`opt_use_cache`), disabled with a caption when the cache is off; passed as `use_cache`
- [x] 6.2 Metrics summary gains `cache_status`, `cached_at`, `saved_cost_usd`; hit caption under the reply; metrics section shows 0 / "—", the saved cost and the status caption
- [x] 6.3 Reports: cache tag and saved cost in the single report; "Caché" column in the comparison; Spanish status labels in one mapping

## 7. Tests

- [x] 7.1 `tests/test_cache.py` with `fakeredis`: key rules, stored entry (no transcription, TTL), hit, evaluation run again, bypass overwrite, disabled (no client), unavailable (broken client, one timeout, event), streaming hit and miss, cancelled and incomplete not stored, refusal stored
- [x] 7.2 Endpoint, health, logging, chat (`AppTest` with a fake cache) and report tests for the new fields and states
- [x] 7.3 Run `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`: all pass

## 8. Verification

- [x] 8.1 You check with Docker, with `REDIS_USERNAME` and `REDIS_PASSWORD` in `.env`: `docker compose up --build`, `/health` shows `cache: ok`, the same `curl` twice gives `miss` then `hit` with `saved_cost_usd`, `use_cache: false` gives `bypass`; a wrong password shows `cache: unavailable` and estimations still work
- [x] 8.2 You check the chat on the host with `REDIS_URL=redis://localhost:6379` and the same credentials: a transcription estimated in the API is a hit in the chat; the toggle forces a fresh call; stopping Redis shows "no disponible" and estimations still work

## 9. Documentation

- [x] 9.1 README (Spanish): "Caché de respuestas" section (what it is versus the prompt cache, Redis 8.12, how to turn it on with and without Docker, the credential variables and the three authentication modes, statuses and the `cache` field, `use_cache`, TTL, privacy, how to flush with the restricted user or `docker compose down -v`), configuration table, `/health` and chat options; test count
- [x] 9.2 CLAUDE.md: layout (`services/cache.py`), configuration variables, request flow with the cache, compose services
