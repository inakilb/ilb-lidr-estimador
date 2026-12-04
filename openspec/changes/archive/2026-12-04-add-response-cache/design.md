# Design

## Context

- **Both entry points share one preparation step.** `generate_estimation()` (API) and `stream_estimation()` (chat) both go through `_prepare()`. It validates the transcription and resolves the effective provider and model (a `model_copy` of the settings), then hands over to `PROVIDERS[name].generate` or `.stream`.
- **Results.** `_build_result()` computes the cost, logs `estimation_generated`, runs `evaluate_estimation()` (rule checks, about 0.05 ms, no LLM) and returns an `EstimationResult`.
- **Streams.** A stream is an `EstimationStream` around a generator: the generator yields deltas and returns the result; `close()` cancels it, and the service logs `estimation_cancelled`.
- **Prompts.** `build_system_prompt(use_examples)` is deterministic and cached, and so is `build_user_message()`. The provider request builders (`_anthropic_request`, `_openai_request`) add the catalog's per-model request options and `MAX_TOKENS`.
- **Processes.** The API (uvicorn) and the chat (Streamlit) are separate processes that call the service in process. A cache shared by both must therefore live outside them.
- **The course's version** (`session_3:estimator/app/services/cache.py`):
  - redis-py, exact match on a SHA-256 of prompt, message, model and knobs, 24 h TTL;
  - catches `RedisError` and carries on (fails open);
  - tests with `fakeredis`;
  - its streaming path stores zero usage and cost, which later non-streaming calls return;
  - `session_4_live` later adds a semantic cache on Redis Stack.

## Goals / Non-Goals

**Goals:**

- One exact-match cache for the API and the chat, with honest accounting:
  - a hit costs 0 and says what it saved;
  - a miss reports the real call;
  - the prompt cache stays visible.
- Off unless `REDIS_URL` is set, and never a reason for an estimation to fail.
- A per-request bypass that also refreshes the entry.
- Room for a semantic cache later, without building it.

**Non-Goals:**

- Semantic or fuzzy matching (similar transcriptions).
- Caching failures, partial streams or incomplete answers.
- A cache admin API (flushing is documented with `redis-cli`).
- Replaying a hit with simulated typing.
- Using Redis in CI.

## Decisions

### 1. Where the cache sits: around the provider call, after `_prepare()`

```text
generate_estimation / stream_estimation
  └─ _prepare()                      settings for this request (provider, model)
       └─ cached_call(...)           new: key → get → hit | call + set
            └─ PROVIDERS[p].generate / .stream
```

- **Why here.** After `_prepare()` everything that shapes the request is known. Before the provider call, a hit can skip it entirely. The API and the chat both pass through this point, so they share the cache without any change to the router or the page logic.
- **Not in the router**, as the course does in its wrapper: the chat would not get it.
- **Not inside each provider**: two copies of the same logic.

### 2. The key: what the LLM sees, nothing else

```python
payload = {
    "system": build_system_prompt(use_examples),
    "user": build_user_message(transcription),
    "provider": settings.llm_provider,
    "model": settings.llm_model,
    "request_options": model_catalog.request_options(settings.llm_model),
    "max_tokens": MAX_TOKENS,
}
key = "estimation:v1:" + sha256(json.dumps(payload, sort_keys=True, ensure_ascii=False))
```

- **The rule**: anything that changes the request goes in; anything applied to the answer afterwards stays out (`evaluate`, `use_cache`).
- **Hashing the full prompt text** means editing an example, the instructions or the language note invalidates old entries without a manual flush. This is the course's good idea, kept.
- **`provider`** is redundant with the model name today, but costs nothing and stays correct if two providers ever share a model name.
- **The `v1` prefix** is bumped if the stored entry format changes.

### 3. What a hit returns: decision 1c from the exploration

`EstimationResult` gains two fields:

- `cache_status: Literal["hit", "miss", "bypass", "disabled", "unavailable"]` (default `"disabled"`, so existing constructions stay valid);
- `cache_saved: CachedCall | None`, a dataclass with the stored token counts, cost, `llm_duration_ms`, `first_token_ms` and `cached_at`.

On a hit:

- tokens 0, `estimated_cost_usd` 0.0, `llm_duration_ms` `None`;
- `first_token_ms` `None` for `generate`, and the lookup time for a stream (the time to the single delta);
- `evaluation` computed again from the stored text when `evaluate` is true.

The API's `EstimationResponse.cache` is `{status, cached_at?, saved_usage?, saved_cost_usd?}`. The `saved_*` fields appear only on a hit (`exclude_none` on that sub-model).

Why the extra fields:

- **Zero rather than the original figures in `usage`.** `usage` and `estimated_cost_usd` mean "what this request consumed". Summing them over many requests, which a dashboard would do, then gives the real spend. The course's zeros were wrong only because they replaced the real figures on a miss, and because nothing said that the call was saved.
- **Three distinguishable cases**:

  ```text
  cache.status == "hit"                         → response cache: no call
  status in (miss, bypass, …) and cache_read > 0 → prompt cache: call at ~10 % input price
  otherwise                                     → full-price call
  ```

### 4. The cache module: a tiny interface, Redis behind it

`app/services/cache.py`:

```python
class ResponseCache(Protocol):
    def get(self, key: str) -> dict | None: ...       # raises CacheUnavailable
    def set(self, key: str, entry: dict, ttl: int) -> None: ...
    def ping(self) -> bool: ...

class RedisResponseCache: ...                         # redis-py, JSON values

def get_cache(settings: Settings) -> ResponseCache | None   # None when REDIS_URL empty
```

- **The client.** `redis.Redis.from_url(url, username=..., password=..., socket_connect_timeout=0.5, socket_timeout=0.5, decode_responses=True)`. It is created once per connection settings (`lru_cache` keyed on the URL, the user and the password's hash, so a credential change gets a new client) and only when a URL is configured. The credentials are passed as arguments, never put into the URL.
- **Errors.**
  - `redis.RedisError` (wrong credentials and ACL refusals included: `AuthenticationError`, `NoPermissionError`) and `OSError` are turned into `CacheUnavailable`.
  - The service catches it, logs `cache_unavailable` with `operation` and `error_type`, and carries on with status `unavailable`.
  - If `get` fails, the service still calls the LLM, but does not try `set` again in the same request: one timeout at most, not two.
- **Why a protocol, not just functions.** Tests swap in a `fakeredis`-backed instance, or a deliberately broken one, through one seam (`get_cache`). A future semantic cache implements the same `get`/`set`, with its own matching logic.

### 5. Bypass and overwrite

`use_cache=False` skips `get`, calls the LLM, and calls `set` with the same key, so the entry is replaced. Its result has status `bypass`, and `cache_stored` is logged with `bypass=true`. This is what you asked for during exploration: a bypassed call refreshes the cached answer.

### 6. Streams

The streaming path wraps the provider generator in a caching generator.

- **Hit**: `yield entry["estimation"]` once, then `return` the hit result. `EstimationStream` is unchanged, and `close()` on a hit has nothing to cancel.
- **Miss or bypass**: `result = yield from provider_stream`; `set(key, entry_from(result))`; `return result_with_status`.
  - `set` runs only after `yield from` completes normally.
  - A `GeneratorExit` from `close()` or a provider exception skips it, so cancelled and failed streams are never stored, without any extra flag.
- **Where the lookup happens.** `stream_estimation()` does its checks eagerly, and the lookup should follow that. So `get` runs when the stream is created, not on the first `next()`: a hit is decided before the chat starts `st.write_stream`, and a Redis timeout cannot appear as a delay inside the stream.

### 7. What is stored

The entry holds:

- the estimation;
- provider, model, `use_examples`;
- the four token counts, cost, `llm_duration_ms`, `first_token_ms`;
- `cached_at` (UTC ISO).

It does not hold the evaluation, the transcription or any request ID.

- **Not the evaluation**, so it is computed again under the current rules.
- **Not the transcription**, which keeps the store from becoming a second copy of client conversations. The estimation still describes the project, so the TTL limits how long it lives (24 h by default), and the README documents `redis-cli FLUSHDB` and the compose volume.
- **Refusals are stored**, being a valid answer to that input; `use_cache=false` is the way out.

### 8. Settings, `/health` and the compose file

- **Settings.** Four fields, with credentials kept out of the URL, as you asked:
  - `redis_url: str | None`: scheme `redis://` or `rediss://`, host, port, optionally `/db`. Empty means off. A URL with a userinfo part (`user:pass@`) is rejected with "put the credentials in REDIS_USERNAME and REDIS_PASSWORD", without echoing the URL.
  - `redis_username: str | None`: the ACL user; empty means Redis's `default` user.
  - `redis_password: SecretStr | None`: never logged or shown. A username without a password is a configuration error, because Redis would refuse it anyway.
  - `cache_ttl_seconds: PositiveInt = 86400`.

  Why separate variables, beyond keeping the secret out of the URL: the URL changes between running inside Compose (`redis://redis:6379`) and on the host (`redis://localhost:6379`), while the credentials stay the same. With separate variables, Compose overrides only the URL and both run modes read the same `REDIS_USERNAME` and `REDIS_PASSWORD` from `.env`.
- **`/health`** adds `cache: Literal["ok", "unavailable", "disabled"]`, using `ping()` with the same 0.5 s timeouts. Wrong credentials also show as `unavailable`. `status` stays `ok`, and `/health` is never degraded by the cache: the Docker `HEALTHCHECK` must not restart a healthy API because Redis is down. No connection detail is ever in the body.
- **Compose: the `redis` service.**
  - Image `redis:8.12-alpine`: Redis 8.12, the current stable release. The minor version is pinned, so patches arrive and a major upgrade is a deliberate change. Alpine is enough for plain `GET`/`SETEX`.
  - Named volume `redis_data`, `restart: unless-stopped`.
  - Port `127.0.0.1:6379:6379`: reachable from the host (Streamlit outside Docker) but not from other machines.
  - Only the two credential variables are passed (`environment: REDIS_USERNAME: ${REDIS_USERNAME:-}`, `REDIS_PASSWORD: ${REDIS_PASSWORD:-}`, interpolated by Compose from `.env`). Not `env_file: .env`, which would hand the LLM keys to the Redis container.
  - **Authentication without exposing the password.** A short start-up script in the service's `command` (`sh -c`) chooses one of three modes:
    - **both variables set**: it writes an ACL file inside the container (`/tmp/users.acl`, mode 600) and runs `redis-server --aclfile /tmp/users.acl`. The file disables the `default` user and creates the configured user with access only to keys `~estimation:*` and only the commands the cache and its maintenance need: `get`, `set`, `del`, `scan`, `ping`, plus the connection handshake commands redis-py sends (`hello`, `client|setinfo`). The exact command list is verified against the image during implementation.
    - **only the password set**: the same file with `user default on >password ~* +@all`, so the password still stays off the command line.
    - **neither set**: `redis-server` with no authentication, for a quick local try.

    The password goes into the file through the environment, so it never appears in `ps`, `docker inspect` arguments or `docker-compose.yml`. Writing the file at start-up keeps a single source of truth (`.env`) and needs no extra file in the repo.
  - **Health check**: `redis-cli` with `--user "$REDIS_USERNAME"` when set, and the password through the `REDISCLI_AUTH` environment variable (not `-a`, which would put it in the process arguments), expecting `PONG`.
- **Compose: the API service.**
  - `environment: REDIS_URL: redis://redis:6379` overrides the host-side URL in `.env`; the credentials come from `env_file: .env` as before.
  - `depends_on: [redis]` in the plain form (start order only), so the API starts even when Redis doesn't come up.
- **`.env.example`** gains `REDIS_URL`, `REDIS_USERNAME`, `REDIS_PASSWORD` and `CACHE_TTL_SECONDS`, empty, with comments (for example `redis://localhost:6379` for the chat on the host).
- **Flushing.** The restricted user cannot run `FLUSHDB`, by design. The README documents:
  - deleting the cache's keys with that same user (`redis-cli --scan --pattern 'estimation:*'` piped to `DEL`, hence `scan` and `del` in the ACL);
  - `docker compose down -v` to drop the volume entirely.

### 9. Chat and reports

- **Options.** A "Usar caché" toggle (`opt_use_cache`), disabled with a caption when the cache is off. Its value is passed as `use_cache`.
- **Metrics summary.** It gains `cache_status`, `cached_at` and `saved_cost_usd`.
- **Display.**
  - The reply shows a caption for a hit ("Desde caché · guardada el 03/12/2026 15:30").
  - The metrics show 0 / "—" plus "Ahorrado 0,0129 $".
  - A status caption appears in every case.
- **Reports.** The cache status appears as a tag, and the saved cost and date in the metrics block. The comparison gains a "Caché" column, and its cost column shows the request's cost.
- **Labels.** Spanish labels for the statuses (`acierto`, `fallo`, `forzada`, `desactivada`, `no disponible`) are used in both places, from one mapping in `app/report.py`.

### 10. Tests

- **`tests/test_cache.py`** (new main spec `response-cache`), with a `fakeredis` client injected through `get_cache`:
  - **key**: stable; changes with each input; same for both `evaluate` values; changes when the prompt changes;
  - **storage**: stored entry contents (no transcription); TTL set;
  - **results**: a hit makes no call and has zero usage plus the saved record; the evaluation is run again on a hit;
  - **bypass**: overwrites;
  - **statuses**: `disabled` without a URL, with no client created; `unavailable` with a broken client (the estimation still succeeds, only one timeout, the event logged);
  - **streams**: a hit is one delta; a cancelled stream is not stored; an incomplete answer is not stored; a refusal is stored.
- **Other suites.**
  - Endpoint: the `cache` field and the `use_cache` option passed through.
  - Health: all three states.
  - Config: URL scheme and TTL validation; credentials in the URL rejected without echoing them; a user without a password rejected; the password never in errors.
  - Logging: event fields; no key or URL.
  - Chat (`AppTest`): toggle disabled without a URL; the hit caption and metrics with a fake cache; bypass from the toggle.
  - Report: the "Caché" column and the saved cost.
  - Structure: `redis` declared as a runtime dependency and `fakeredis` in `dev`.
  - Docker: the compose redis service (image `redis:8.12-alpine`, port bound to `127.0.0.1`, only the two credential variables passed, no password in the file or the command) and the `REDIS_URL` override.
- **Isolation.** `conftest.py` already clears `CONFIG_VARS`. `REDIS_URL`, `REDIS_USERNAME`, `REDIS_PASSWORD` and `CACHE_TTL_SECONDS` join that list, and `get_cache`'s cache is cleared between tests, so no test ever touches a real Redis.

## Risks / Trade-offs

- **[The cache freezes one sample of a non-deterministic model]** → That is the point of a cache. `use_cache=false` refreshes the entry, and the 24 h TTL bounds staleness.
- **[Two identical requests at the same time both miss and both call]** → Acceptable: the last write wins, and both answers are valid. A lock would add complexity for a rare, cheap case.
- **[Redis down adds latency]** → 0.5 s connect and read timeouts, and at most one failed operation per request (no `set` after a failed `get`).
- **[Cached estimations reveal client projects]** → The transcription is never stored, entries expire, and the README documents flushing. Redis listens only on the compose network plus localhost.
- **[The Redis password leaks]** → It lives only in `REDIS_PASSWORD`, never in the URL, which is rejected if it carries credentials. It is a `SecretStr`, never logged or shown in `/health`, and kept off the server's command line through the ACL file and `REDISCLI_AUTH`. Configuration errors name the field only.
- **[The ACL command list misses a command redis-py needs]** → The cache would show `unavailable`, not fail. The list is checked against `redis:8.12-alpine` with the real client during implementation (task 5.2) and covered by the manual check (task 8.1).
- **[Redis reachable from the network]** → The port is published on `127.0.0.1` only, and the restricted user can only touch `estimation:*` keys.
- **[The image grows with `redis`]** → A pure-Python client of about 1 MB; negligible next to the 229 MB image.
- **[A hit hides an improvement to the prompt]** → Impossible by construction: the prompt text is part of the key.

## Migration Plan

Additive. Steps:

1. `uv add redis`, then `uv add --dev fakeredis`;
2. re-export `requirements.txt`;
3. implement.

With `REDIS_URL` unset, behaviour is unchanged apart from `cache: {"status": "disabled"}` in responses and `/health`.

To turn the cache on:

- set `REDIS_USERNAME` and `REDIS_PASSWORD` in `.env` (recommended);
- with Docker, `docker compose up` (it sets `REDIS_URL` for the API itself);
- outside Docker, run Redis (for example `docker compose up redis`) and set `REDIS_URL=redis://localhost:6379` in `.env`; the same credentials apply.

Rollback: revert the commit; Redis data can be discarded.

## Open Questions

None.
