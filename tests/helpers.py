"""Plain test helpers (no fixtures): settings builders, fake responses, fake clients, SDK errors."""

from pathlib import Path
from types import SimpleNamespace
from typing import Any, Self

import httpx2
from pydantic import SecretStr

from app.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent

FAKE_ANTHROPIC_KEY = "sk-ant-test-FAKE-KEY-0001"
FAKE_OPENAI_KEY = "sk-proj-test-FAKE-KEY-0002"


def make_settings(**overrides: Any) -> Settings:
    """Settings that never read .env; Anthropic with a fake key unless overridden."""
    values: dict[str, Any] = {"anthropic_api_key": SecretStr(FAKE_ANTHROPIC_KEY)}
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_openai_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "llm_provider": "openai",
        "openai_api_key": SecretStr(FAKE_OPENAI_KEY),
    }
    values.update(overrides)
    return make_settings(**values)


# --------------------------------------------------------------------------- fake responses


def anthropic_response(
    text: str = "## Estimación: Test\n\n### Desglose de tareas\n...",
    *,
    stop_reason: str = "end_turn",
    blocks: list | None = None,
    stop_details: Any = None,
    input_tokens: int = 300,
    output_tokens: int = 1500,
    cache_read: int = 6400,
    cache_write: int = 0,
) -> SimpleNamespace:
    content = blocks if blocks is not None else [SimpleNamespace(type="text", text=text)]
    usage = SimpleNamespace(
        input_tokens=input_tokens,
        output_tokens=output_tokens,
        cache_read_input_tokens=cache_read,
        cache_creation_input_tokens=cache_write,
    )
    return SimpleNamespace(
        content=content,
        stop_reason=stop_reason,
        stop_details=stop_details,
        usage=usage,
        model="snapshot",
        _request_id="req_test",
    )


def openai_response(
    content: str | None = "## Estimación: Test\n...",
    *,
    finish_reason: str = "stop",
    refusal: str | None = None,
    prompt_tokens: int = 6800,
    cached: int = 6656,
    cache_write: int | None = None,
    completion_tokens: int = 900,
) -> SimpleNamespace:
    details = SimpleNamespace(cached_tokens=cached, cache_write_tokens=cache_write)
    usage = SimpleNamespace(
        prompt_tokens=prompt_tokens,
        completion_tokens=completion_tokens,
        prompt_tokens_details=details,
    )
    message = SimpleNamespace(content=content, refusal=refusal)
    choice = SimpleNamespace(finish_reason=finish_reason, message=message)
    return SimpleNamespace(choices=[choice], usage=usage, id="chatcmpl_test", model="gpt-snapshot")


# --------------------------------------------------------------------------- fake clients


class FakeLLMClient:
    """Records `create(**kwargs)` and `stream(**kwargs)` calls; returns `result` or raises it if
    it is an exception.

    Exposes `client.messages.create` / `client.messages.stream` (Anthropic) and
    `client.chat.completions.create` (OpenAI). For streaming, `result` is a fake stream:
    `FakeAnthropicStream` (returned by `stream()`) or `FakeOpenAIStream` (returned by
    `create(stream=True, ...)`).
    """

    def __init__(self, result: Any):
        self.result = result
        self.calls: list[dict[str, Any]] = []
        self.messages = self
        self.chat = self
        self.completions = self

    def create(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result

    def stream(self, **kwargs: Any) -> Any:
        return self.create(**kwargs)


# --------------------------------------------------------------------------- fake streams


class FakeAnthropicStream:
    """Stands in for the SDK's `MessageStream` (and its manager): a context manager with
    `text_stream`, `get_final_message()`, `current_message_snapshot`, `request_id`, `close()`.

    `error` is raised by `text_stream` after `error_after` deltas. `closed` records whether
    the stream was closed (by `close()` or by leaving the `with` block).
    """

    def __init__(
        self,
        deltas: list[str],
        final: Any = None,
        *,
        error: BaseException | None = None,
        error_after: int = 0,
    ):
        self.deltas = deltas
        self.final = final if final is not None else anthropic_response("".join(deltas))
        self.error = error
        self.error_after = error_after
        self.request_id = "req_stream"
        self.started = False  # message_start received: input usage known
        self.closed = False

    def __enter__(self) -> Self:
        return self

    def __exit__(self, *exc: object) -> None:
        self.closed = True

    def close(self) -> None:
        self.closed = True

    @property
    def text_stream(self):
        self.started = True
        for i, delta in enumerate(self.deltas):
            if self.error is not None and i == self.error_after:
                raise self.error
            yield delta
        if self.error is not None and self.error_after >= len(self.deltas):
            raise self.error

    @property
    def current_message_snapshot(self) -> Any:
        assert self.started  # like the SDK: no snapshot before the first event
        return SimpleNamespace(model=self.final.model, usage=self.final.usage)

    def get_final_message(self) -> Any:
        return self.final


def openai_chunks(
    deltas: list[str],
    *,
    finish_reason: str | None = "stop",
    usage: Any = "default",
    refusal: list[str] | None = None,
) -> list[SimpleNamespace]:
    """The chunk sequence of an OpenAI stream with `include_usage`: content (and refusal)
    deltas, a chunk with the finish reason, then a usage chunk with `choices == []`.
    `usage=None` leaves the usage chunk out."""

    def chunk(choices: list, chunk_usage: Any = None) -> SimpleNamespace:
        return SimpleNamespace(
            id="chatcmpl_stream", model="gpt-snapshot", choices=choices, usage=chunk_usage
        )

    def choice(content=None, refusal_part=None, finish=None) -> SimpleNamespace:
        delta = SimpleNamespace(content=content, refusal=refusal_part)
        return SimpleNamespace(delta=delta, finish_reason=finish)

    chunks = [chunk([choice(content=d)]) for d in deltas]
    chunks += [chunk([choice(refusal_part=r)]) for r in refusal or []]
    chunks.append(chunk([choice(finish=finish_reason)]))
    if usage == "default":
        usage = openai_response().usage
    if usage is not None:
        chunks.append(chunk([], usage))
    return chunks


class FakeOpenAIStream:
    """Stands in for the SDK's `Stream[ChatCompletionChunk]`: iterable, with `close()`.

    `error` is raised after `error_after` chunks; `closed` records `close()`.
    """

    def __init__(
        self, chunks: list[Any], *, error: BaseException | None = None, error_after: int = 0
    ):
        self.chunks = chunks
        self.error = error
        self.error_after = error_after
        self.closed = False

    def __iter__(self):
        for i, item in enumerate(self.chunks):
            if self.error is not None and i == self.error_after:
                raise self.error
            yield item

    def close(self) -> None:
        self.closed = True


# --------------------------------------------------------------------------- log events


def events(caplog: Any, name: str | None = None) -> list[dict[str, Any]]:
    """The structlog events captured by `caplog` (each record's event dict), optionally by name."""
    found = [r.msg for r in caplog.records if isinstance(r.msg, dict)]
    return [e for e in found if name is None or e.get("event") == name]


# --------------------------------------------------------------------------- SDK errors


def status_error(
    sdk_error_cls: type,
    status_code: int,
    *,
    message: str = "boom",
    body: Any = None,
    url: str = "https://api.test/v1",
    headers: dict[str, str] | None = None,
):
    """Build an SDK APIStatusError subclass instance (anthropic or openai) for a given status."""
    request = httpx2.Request("POST", url)
    response = httpx2.Response(
        status_code,
        request=request,
        headers={"request-id": "req_x", "x-request-id": "req_x", **(headers or {})},
    )
    return sdk_error_cls(message, response=response, body=body)


def timeout_error(sdk: Any):
    return sdk.APITimeoutError(request=httpx2.Request("POST", "https://api.test/v1"))


def connection_error(sdk: Any):
    return sdk.APIConnectionError(request=httpx2.Request("POST", "https://api.test/v1"))


# --------------------------------------------------------------------------- response cache

FAKE_REDIS_URL = "redis://cache.test:6379/0"
FAKE_REDIS_PASSWORD = "redis-test-FAKE-PASS-0003"


def install_fake_redis(monkeypatch: Any, *, connected: bool = True) -> Any:
    """Make the cache module's Redis client an in-memory fakeredis server.

    `redis.Redis.from_url` is replaced, so the real client-building code runs. Returns the fake
    client: inspect its keys and TTLs, and `client.connections`, the keyword arguments each
    client was built with. With `connected=False`, every command fails with a ConnectionError,
    as when Redis is down.
    """
    import fakeredis
    import redis

    server = fakeredis.FakeServer()
    server.connected = connected
    client = fakeredis.FakeRedis(server=server, decode_responses=True)
    client.connections = []

    def fake_from_url(url: str, **kwargs: Any) -> Any:
        client.connections.append({"url": url, **kwargs})
        return client

    monkeypatch.setattr(redis.Redis, "from_url", fake_from_url)
    return client
