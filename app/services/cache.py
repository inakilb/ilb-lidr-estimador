"""Exact-match response cache for estimations (Redis).

The service (`app.services.llm_service`) looks an estimation up before calling the LLM and
stores it after a successful call, so the API and the chat share the same cache. The cache is
off when `REDIS_URL` is empty: no client is created and every result reports `disabled`.

The key is a SHA-256 of everything that changes the request sent to the LLM (system prompt
text, user message, provider, model, the model's request options, `max_tokens`), so editing
the prompt or an example invalidates old entries without a flush. Entries hold the estimation
and the call's usage, cost and timing, never the transcription.

Every Redis problem (connection refused, timeout, wrong credentials, a command the ACL user may
not run) becomes `CacheUnavailable`; the service then calls the LLM anyway (fail open). The
credentials come from `REDIS_USERNAME` and `REDIS_PASSWORD`, never from the URL.
"""

import hashlib
import json
from functools import lru_cache
from typing import Any, Protocol

import redis

from app.config import Settings

KEY_PREFIX = "estimation:v1:"
# Short timeouts: a down cache must not slow estimations noticeably (fail open).
SOCKET_TIMEOUT_SECONDS = 0.5


class CacheUnavailable(Exception):
    """The cache could not be read or written. The message never contains connection details."""

    def __init__(self, operation: str, error: BaseException):
        super().__init__(f"cache {operation} failed: {type(error).__name__}")
        self.operation = operation
        self.error_type = type(error).__name__


class ResponseCache(Protocol):
    """What the service needs from a cache. A semantic cache could implement it later."""

    def get(self, key: str) -> dict[str, Any] | None: ...

    def set(self, key: str, entry: dict[str, Any], ttl_seconds: int) -> None: ...

    def ping(self) -> bool: ...


class RedisResponseCache:
    """`ResponseCache` on Redis: JSON values with a TTL (`SET ... EX`)."""

    def __init__(self, client: redis.Redis):
        self._client = client

    def get(self, key: str) -> dict[str, Any] | None:
        try:
            raw = self._client.get(key)
        except (redis.RedisError, OSError) as e:
            raise CacheUnavailable("get", e) from None
        if not raw:
            return None
        try:
            entry = json.loads(raw)
        except ValueError:
            return None  # an unreadable entry is a miss; the next call replaces it
        return entry if isinstance(entry, dict) else None

    def set(self, key: str, entry: dict[str, Any], ttl_seconds: int) -> None:
        try:
            self._client.set(key, json.dumps(entry, ensure_ascii=False), ex=ttl_seconds)
        except (redis.RedisError, OSError) as e:
            raise CacheUnavailable("set", e) from None

    def ping(self) -> bool:
        try:
            return bool(self._client.ping())
        except (redis.RedisError, OSError) as e:
            raise CacheUnavailable("ping", e) from None


def cache_key(**request: Any) -> str:
    """`estimation:v1:` + SHA-256 of the canonical JSON of the request parts."""
    payload = json.dumps(request, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return KEY_PREFIX + hashlib.sha256(payload.encode("utf-8")).hexdigest()


def key_prefix(key: str) -> str:
    """The part of a key that may be logged: the first 16 hex characters of the digest."""
    return key.removeprefix(KEY_PREFIX)[:16]


@lru_cache
def _redis_client(url: str, username: str | None, password: str | None) -> redis.Redis:
    """One client (connection pool) per connection settings. The credentials are passed as
    arguments, never put into the URL."""
    return redis.Redis.from_url(
        url,
        username=username,
        password=password,
        socket_connect_timeout=SOCKET_TIMEOUT_SECONDS,
        socket_timeout=SOCKET_TIMEOUT_SECONDS,
        decode_responses=True,
    )


def get_cache(settings: Settings) -> ResponseCache | None:
    """The configured cache, or None when `REDIS_URL` is empty (no client is created)."""
    if not settings.redis_url:
        return None
    password = settings.redis_password.get_secret_value() if settings.redis_password else None
    return RedisResponseCache(_redis_client(settings.redis_url, settings.redis_username, password))


def clear_clients() -> None:
    """Forget the cached clients (tests, or after the settings change)."""
    _redis_client.cache_clear()
