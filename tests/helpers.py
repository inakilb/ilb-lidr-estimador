"""Plain test helpers (no fixtures): settings builders, fake LiteLLM responses, streams and
errors, log events, fake Redis."""

import json
import os
from pathlib import Path
from typing import Any

os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
os.environ.setdefault("LITELLM_MODE", "PRODUCTION")  # no `.env` loading at import (see llm_service)

import httpx
import litellm
from litellm import Choices, Message, ModelResponse, Usage
from litellm.types.utils import (
    CompletionTokensDetailsWrapper,
    Delta,
    ModelResponseStream,
    PromptTokensDetailsWrapper,
    StreamingChoices,
)
from pydantic import SecretStr

import api_client
from app.config import Settings

REPO_ROOT = Path(__file__).resolve().parent.parent

FAKE_ANTHROPIC_KEY = "sk-ant-test-FAKE-KEY-0001"
# The three prompt parameters every estimation request must send (session 4): the defaults
# GET /api/v1/config suggests, which give the format the automatic evaluation checks.
PARAMS = {"project_type": "web_saas", "detail_level": "detailed", "output_format": "phases_table"}
FAKE_OPENAI_KEY = "sk-proj-test-FAKE-KEY-0002"
FAKE_GEMINI_KEY = "AIza-test-FAKE-KEY-0004"


def make_settings(**overrides: Any) -> Settings:
    """Settings that never read .env; Anthropic with a fake key unless overridden."""
    values: dict[str, Any] = {"anthropic_api_key": SecretStr(FAKE_ANTHROPIC_KEY)}
    values.update(overrides)
    return Settings(_env_file=None, **values)


def make_gemini_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "llm_provider": "gemini",
        "gemini_api_key": SecretStr(FAKE_GEMINI_KEY),
    }
    values.update(overrides)
    return make_settings(**values)


def make_openai_settings(**overrides: Any) -> Settings:
    values: dict[str, Any] = {
        "llm_provider": "openai",
        "openai_api_key": SecretStr(FAKE_OPENAI_KEY),
    }
    values.update(overrides)
    return make_settings(**values)


# --------------------------------------------------------------------------- fake responses
#
# The service calls LiteLLM (`llm_service._completion`), so these build LiteLLM objects shaped
# as LiteLLM returns them: `prompt_tokens` INCLUDES the cache-read and cache-write tokens, and
# `finish_reason` is OpenAI-style. The helpers keep their provider-flavoured arguments.

ANTHROPIC_FINISH = {"end_turn": "stop", "max_tokens": "length", "refusal": "content_filter"}


def _usage(prompt: int, completion: int, cache_read: int, cache_write: int | None) -> Usage:
    return Usage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=prompt + completion,
        cache_read_input_tokens=cache_read,
        cache_creation_input_tokens=cache_write or 0,
        prompt_tokens_details=PromptTokensDetailsWrapper(
            cached_tokens=cache_read, cache_write_tokens=cache_write
        ),
    )


def anthropic_response(
    text: str = "## Estimación: Test\n\n### Desglose de tareas\n...",
    *,
    stop_reason: str = "end_turn",
    blocks: list | None = None,
    input_tokens: int = 300,
    output_tokens: int = 1500,
    cache_read: int = 6400,
    cache_write: int = 0,
) -> ModelResponse:
    """An Anthropic answer as LiteLLM returns it (thinking blocks go to `reasoning_content`)."""
    if blocks is not None:
        text = "".join(b.text for b in blocks if b.type == "text")
        thinking = "".join(getattr(b, "thinking", "") for b in blocks if b.type == "thinking")
    else:
        thinking = None
    message = Message(content=text, role="assistant", reasoning_content=thinking or None)
    response = ModelResponse(
        id="msg_test",
        model="snapshot",
        choices=[
            Choices(
                index=0,
                finish_reason=ANTHROPIC_FINISH.get(stop_reason, stop_reason),
                message=message,
            )
        ],
        usage=_usage(
            input_tokens + cache_read + cache_write, output_tokens, cache_read, cache_write
        ),
    )
    response._hidden_params = {"additional_headers": {"llm_provider-request-id": "req_test"}}
    return response


def openai_response(
    content: str | None = "## Estimación: Test\n...",
    *,
    finish_reason: str = "stop",
    refusal: str | None = None,
    prompt_tokens: int = 6800,
    cached: int = 6656,
    cache_write: int | None = None,
    completion_tokens: int = 900,
) -> ModelResponse:
    """An OpenAI answer as LiteLLM returns it (`prompt_tokens` includes the cached tokens)."""
    message = Message(content=content, role="assistant")
    message.refusal = refusal
    usage = _usage(prompt_tokens, completion_tokens, cached, cache_write)
    usage.cache_read_input_tokens = None  # OpenAI reports cache use only in the details
    usage.cache_creation_input_tokens = None
    return ModelResponse(
        id="chatcmpl_test",
        model="gpt-snapshot",
        choices=[Choices(index=0, finish_reason=finish_reason, message=message)],
        usage=usage,
    )


# --------------------------------------------------------------------------- fake LiteLLM


class FakeCompletion:
    """Stands in for `litellm.completion`: records each call's kwargs and returns `result`, or
    raises it if it is an exception. For streaming, `result` is a fake stream."""

    def __init__(self, result: Any):
        self.result = result
        self.calls: list[dict[str, Any]] = []

    def __call__(self, **kwargs: Any) -> Any:
        self.calls.append(kwargs)
        if isinstance(self.result, BaseException):
            raise self.result
        return self.result


FakeLLMClient = FakeCompletion  # the name the tests used for the SDK fakes


# --------------------------------------------------------------------------- fake streams


def _gemini_usage(prompt: int, cached: int, completion: int, reasoning: int) -> Usage:
    """Gemini usage as LiteLLM reports it: `prompt_tokens` includes the implicitly cached
    tokens (in the details only), `completion_tokens` includes the thinking tokens."""
    usage = Usage(
        prompt_tokens=prompt,
        completion_tokens=completion,
        total_tokens=prompt + completion,
        prompt_tokens_details=PromptTokensDetailsWrapper(cached_tokens=cached),
        completion_tokens_details=CompletionTokensDetailsWrapper(reasoning_tokens=reasoning),
    )
    usage.cache_read_input_tokens = None
    usage.cache_creation_input_tokens = None
    return usage


def gemini_response(
    content: str | None = "## Estimación: Test\n\n### Desglose de tareas\n...",
    *,
    finish_reason: str = "stop",
    prompt_tokens: int = 6900,
    cached: int = 6144,
    completion_tokens: int = 1900,
    reasoning_tokens: int = 400,
) -> ModelResponse:
    """A Gemini answer as LiteLLM returns it: OpenAI-style choices and finish reason, the
    response `id` from Gemini's `responseId`, no request-ID header."""
    return ModelResponse(
        id="resp_gemini_test",
        model="gemini-snapshot",
        choices=[
            Choices(
                index=0,
                finish_reason=finish_reason,
                message=Message(content=content, role="assistant"),
            )
        ],
        usage=_gemini_usage(prompt_tokens, cached, completion_tokens, reasoning_tokens),
    )


def _chunk(choices: list, *, model: str, chunk_id: str, usage: Any = None) -> ModelResponseStream:
    chunk = ModelResponseStream(id=chunk_id, model=model, choices=choices)
    if usage is not None:
        chunk.usage = usage
    return chunk


def _stream_choice(content=None, refusal_part=None, finish=None) -> StreamingChoices:
    delta = Delta(content=content)
    if refusal_part is not None:
        delta.refusal = refusal_part
    return StreamingChoices(index=0, delta=delta, finish_reason=finish)


class FakeLiteLLMStream:
    """Stands in for LiteLLM's `CustomStreamWrapper`: iterable chunks, `close()`, and the
    provider request ID in `_hidden_params`. `error` is raised after `error_after` chunks;
    `closed` records `close()`; `started` whether iteration began."""

    def __init__(
        self,
        chunks: list[Any],
        *,
        error: BaseException | None = None,
        error_after: int = 0,
        request_id: str | None = None,
    ):
        self.chunks = chunks
        self.error = error
        self.error_after = error_after
        self.closed = False
        self.started = False
        self.id = chunks[0].id if chunks else None
        self._hidden_params = (
            {"additional_headers": {"llm_provider-request-id": request_id}} if request_id else {}
        )

    def __iter__(self):
        self.started = True
        for i, item in enumerate(self.chunks):
            if self.error is not None and i == self.error_after:
                raise self.error
            yield item
        if self.error is not None and self.error_after >= len(self.chunks):
            raise self.error

    def close(self) -> None:
        self.closed = True


class FakeAnthropicStream(FakeLiteLLMStream):
    """An Anthropic stream through LiteLLM: text deltas, then a chunk with the finish reason,
    then the usage chunk, all taken from `final` (an `anthropic_response`). `error` is raised
    after `error_after` text deltas."""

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
        model, finish = self.final.model, self.final.choices[0].finish_reason
        chunks = [
            _chunk([_stream_choice(content=d)], model=model, chunk_id="chatcmpl-a") for d in deltas
        ]
        chunks.append(_chunk([_stream_choice(finish=finish)], model=model, chunk_id="chatcmpl-a"))
        chunks.append(_chunk([], model=model, chunk_id="chatcmpl-a", usage=self.final.usage))
        super().__init__(chunks, error=error, error_after=error_after, request_id="req_stream")


def openai_chunks(
    deltas: list[str],
    *,
    finish_reason: str | None = "stop",
    usage: Any = "default",
    refusal: list[str] | None = None,
) -> list[ModelResponseStream]:
    """The chunk sequence of an OpenAI stream with `include_usage`, as LiteLLM yields it:
    content (and refusal) deltas, a chunk with the finish reason, then a usage chunk with
    `choices == []`. `usage=None` leaves the usage chunk out."""
    kw = {"model": "gpt-snapshot", "chunk_id": "chatcmpl_stream"}
    chunks = [_chunk([_stream_choice(content=d)], **kw) for d in deltas]
    chunks += [_chunk([_stream_choice(refusal_part=r)], **kw) for r in refusal or []]
    chunks.append(_chunk([_stream_choice(finish=finish_reason)], **kw))
    if usage == "default":
        usage = openai_response().usage
    if usage is not None:
        chunks.append(_chunk([], usage=usage, **kw))
    return chunks


class FakeOpenAIStream(FakeLiteLLMStream):
    """An OpenAI stream through LiteLLM (no request-ID header: the chunk ID is used)."""


def gemini_chunks(
    deltas: list[str], *, finish_reason: str | None = "stop", usage: Any = "default"
) -> list[ModelResponseStream]:
    """A Gemini stream as LiteLLM yields it: text deltas, then the finish reason on a chunk that
    also carries the usage (Gemini sends usage metadata with its chunks, not on an empty one)."""
    kw = {"model": "gemini-snapshot", "chunk_id": "resp_gemini_stream"}
    chunks = [_chunk([_stream_choice(content=d)], **kw) for d in deltas]
    if usage == "default":
        usage = gemini_response().usage
    chunks.append(_chunk([_stream_choice(finish=finish_reason)], usage=usage, **kw))
    return chunks


class FakeGeminiStream(FakeLiteLLMStream):
    """A Gemini stream through LiteLLM (no request-ID header: the response ID is used)."""


# --------------------------------------------------------------------------- log events


def events(caplog: Any, name: str | None = None) -> list[dict[str, Any]]:
    """The structlog events captured by `caplog` (each record's event dict), optionally by name."""
    found = [r.msg for r in caplog.records if isinstance(r.msg, dict)]
    return [e for e in found if name is None or e.get("event") == name]


def sse_events(response: Any) -> list[tuple[str, Any]]:
    """The Server-Sent Events of a streamed `httpx`/`TestClient` response, as (event, data)
    pairs with the JSON data decoded, parsed by the chat's own parser (`api_client`)."""
    return list(api_client.sse_events(response.iter_lines()))


# --------------------------------------------------------------------------- LiteLLM errors

_ERRORS_BY_STATUS = {
    400: litellm.BadRequestError,
    401: litellm.AuthenticationError,
    403: litellm.PermissionDeniedError,
    404: litellm.NotFoundError,
    429: litellm.RateLimitError,
    500: litellm.InternalServerError,
    503: litellm.ServiceUnavailableError,
}


def status_error(
    error_cls: type | None,
    status_code: int,
    *,
    message: str = "boom",
    body: Any = None,
    url: str = "https://api.test/v1",
    headers: dict[str, str] | None = None,
    provider: str = "anthropic",
):
    """A LiteLLM exception for an HTTP status, as LiteLLM raises it for a provider error.

    The class follows the status (`error_cls` is only documentation at the call sites). The
    provider's error body is embedded in the message, as
    LiteLLM does, so codes such as `insufficient_quota` can be found in it.
    """
    request = httpx.Request("POST", url)
    response = httpx.Response(
        status_code,
        request=request,
        headers={"request-id": "req_x", "x-request-id": "req_x", **(headers or {})},
    )
    text = message if body is None else f"{message} {json.dumps(body)}"
    # The status decides the class (each LiteLLM class carries a fixed status code).
    cls = _ERRORS_BY_STATUS.get(status_code)
    if cls is None:
        return litellm.APIError(
            status_code, text, llm_provider=provider, model="m", request=request, response=response
        )
    if cls is litellm.BadRequestError or cls is litellm.NotFoundError:
        return cls(text, model="m", llm_provider=provider, response=response)
    return cls(text, llm_provider=provider, model="m", response=response)


def timeout_error(_sdk: Any = None):
    return litellm.Timeout("Request timed out.", model="m", llm_provider="anthropic")


def connection_error(_sdk: Any = None):
    return litellm.APIConnectionError(
        "Connection error.",
        llm_provider="anthropic",
        model="m",
        request=httpx.Request("POST", "https://api.test/v1"),
    )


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
