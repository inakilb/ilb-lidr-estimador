"""HTTP routes for software estimations.

`POST /estimate` receives a meeting transcription and returns the estimation generated
by `app.services.llm_service`. `POST /estimate/stream` takes the same request and streams
the estimation as Server-Sent Events. The app includes this router with the `/api/v1`
prefix, so the routes are served at `POST /api/v1/estimate` and
`POST /api/v1/estimate/stream`. The request and response models live in
`app.schemas.estimation`.

Service errors are mapped to HTTP status codes:

- `UnsupportedModelError` -> 422
- `ProviderNotConfiguredError` -> 422
- `UnsupportedProviderError` -> 501
- `LLMUpstreamError` (retryable) -> 503 with `Retry-After`
- `LLMUpstreamError` (not retryable) -> 502
- `IncompleteEstimationError` -> 502
- invalid configuration -> 500

The stream route waits for the first text delta before it starts the response, so every
failure up to then is the same HTTP error as for `POST /estimate`. A failure after the first
token is sent as a final `error` event with the same status code.
"""

from collections.abc import AsyncIterator

import anyio
from fastapi import APIRouter, Depends, HTTPException, status
from fastapi.concurrency import run_in_threadpool
from pydantic import ValidationError
from sse_starlette import EventSourceResponse, ServerSentEvent

from app.config import Settings, describe_config_error, get_settings
from app.logging_config import get_logger
from app.schemas.estimation import (
    ErrorResponse,
    EstimationRequest,
    EstimationResponse,
    StreamError,
    TokenEvent,
)
from app.services.llm_service import (
    EstimationStream,
    IncompleteEstimationError,
    LLMServiceError,
    LLMUpstreamError,
    ProviderNotConfiguredError,
    UnsupportedModelError,
    UnsupportedProviderError,
    generate_estimation,
    stream_estimation,
)

log = get_logger(__name__)

# The service already logs these failures (llm_request_failed, estimation_incomplete) with
# their details; the router only records the HTTP mapping for them.
_LOGGED_BY_SERVICE = (LLMUpstreamError, IncompleteEstimationError)

router = APIRouter(tags=["estimations"])

RETRY_AFTER_SECONDS = 30

# Returned by next() when the stream has ended, so StopIteration never crosses an await.
_END = object()


# --------------------------------------------------------------------------- dependencies


def settings_dependency() -> Settings:
    """Provide the settings; an invalid configuration becomes a 500 with a safe message."""
    try:
        return get_settings()
    except ValidationError as e:
        problems = describe_config_error(e)
        log.error("invalid_configuration", problems=problems)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Service misconfigured: {problems}",
        ) from None


# --------------------------------------------------------------------------- error mapping


def _error_status(error: LLMServiceError) -> tuple[int, dict[str, str] | None]:
    """The HTTP status code (and headers) a service error maps to."""
    if isinstance(error, (UnsupportedModelError, ProviderNotConfiguredError)):
        return status.HTTP_422_UNPROCESSABLE_CONTENT, None
    if isinstance(error, UnsupportedProviderError):
        return status.HTTP_501_NOT_IMPLEMENTED, None
    if isinstance(error, LLMUpstreamError) and error.retryable:
        return status.HTTP_503_SERVICE_UNAVAILABLE, {"Retry-After": str(RETRY_AFTER_SECONDS)}
    return status.HTTP_502_BAD_GATEWAY, None  # non-retryable upstream failure or incomplete


def _log_failure(error: LLMServiceError, status_code: int, *, streamed: bool) -> None:
    details = {} if isinstance(error, _LOGGED_BY_SERVICE) else {"error": str(error)}
    log.warning(
        "estimation_failed",
        status_code=status_code,
        error_type=type(error).__name__,
        streamed=streamed,
        **details,
    )


def _to_http_exception(error: LLMServiceError) -> HTTPException:
    """Translate a service error into the HTTP error the client receives."""
    status_code, headers = _error_status(error)
    _log_failure(error, status_code, streamed=False)
    return HTTPException(status_code=status_code, detail=str(error), headers=headers)


def _stream_error(error: LLMServiceError) -> StreamError:
    """Translate a service error raised after the first token into an `error` event."""
    status_code, _ = _error_status(error)
    _log_failure(error, status_code, streamed=True)
    if isinstance(error, LLMUpstreamError):
        retryable, reason = error.retryable, error.reason
    elif isinstance(error, IncompleteEstimationError):
        retryable, reason = False, "incomplete"
    else:  # not raised by a stream once it has started; mapped for completeness
        retryable, reason = False, "rejected"
    return StreamError(
        status_code=status_code, detail=str(error), retryable=retryable, reason=reason
    )


def _internal_stream_error(error: Exception) -> StreamError:
    """An unexpected exception after the first token: logged with its traceback, sent with a
    generic message (the headers are already sent, so the middleware cannot answer a 500)."""
    log.exception(  # called from the `except` block: the traceback is the current one
        "estimation_failed",
        status_code=500,
        error_type=type(error).__name__,
        streamed=True,
    )
    return StreamError(
        status_code=500, detail="Internal server error", retryable=False, reason="internal"
    )


# --------------------------------------------------------------------------- documentation

_ERROR_RESPONSES: dict[int | str, dict] = {
    status.HTTP_500_INTERNAL_SERVER_ERROR: {
        "model": ErrorResponse,
        "description": "Service misconfigured.",
    },
    status.HTTP_501_NOT_IMPLEMENTED: {
        "model": ErrorResponse,
        "description": "LLM provider not implemented.",
    },
    status.HTTP_502_BAD_GATEWAY: {
        "model": ErrorResponse,
        "description": "The LLM provider failed (invalid key, no credits, model not found) "
        "or returned an unusable estimation.",
    },
    status.HTTP_503_SERVICE_UNAVAILABLE: {
        "model": ErrorResponse,
        "description": "The LLM provider is temporarily unavailable; retry after `Retry-After` seconds.",
    },
}

_STREAM_EXAMPLE = (
    'event: token\r\ndata: {"text":"## Estimación"}\r\n\r\n'
    'event: token\r\ndata: {"text":": landing page\\n"}\r\n\r\n'
    'event: done\r\ndata: {"estimation":"## Estimación: landing page\\n","model":'
    '"claude-haiku-4-5","provider":"anthropic", ...}\r\n\r\n'
)

_STREAM_DESCRIPTION = """\
Same request as `POST /api/v1/estimate`; the estimation arrives as Server-Sent Events, each
with a JSON `data` payload:

- `token`: `{"text": ...}`, one per text delta, in order;
- `done`: the full `EstimationResponse` (the body `POST /api/v1/estimate` returns), last;
- `error`: `{"status_code", "detail", "retryable", "reason"}`, last, for a failure after the
  first token.

The response starts only once the first token is ready (cache hit: at once; otherwise the
model's time to first token, including retries and provider fallback), so every earlier
failure is a normal HTTP error with the same status code and `detail` as
`POST /api/v1/estimate`. Lines starting with `:` are keep-alive comments. Closing the
connection stops the estimation."""


# --------------------------------------------------------------------------- routes


@router.post(
    "/estimate",
    response_model=EstimationResponse,
    summary="Generate a software estimation from a meeting transcription",
    description=(
        "Sends the transcription to the LLM together with the static example estimations "
        "(CAG) and returns the generated estimation in Spanish, with token usage and cost."
    ),
    responses=_ERROR_RESPONSES,
)
def estimate(
    request: EstimationRequest,
    settings: Settings = Depends(settings_dependency),
) -> EstimationResponse:
    """Generate the estimation for the request's transcription."""
    try:
        result = generate_estimation(
            request.transcription,
            settings,
            use_examples=request.use_examples,
            evaluate=request.evaluate,
            provider=request.provider,
            model=request.model,
            use_cache=request.use_cache,
        )
    except LLMServiceError as e:
        raise _to_http_exception(e) from e
    return EstimationResponse.from_result(result)


@router.post(
    "/estimate/stream",
    summary="Stream a software estimation as Server-Sent Events",
    description=_STREAM_DESCRIPTION,
    response_class=EventSourceResponse,
    responses={
        status.HTTP_200_OK: {
            "description": "The estimation as `token` events, then `done` (or `error`).",
            "content": {
                "text/event-stream": {
                    "schema": {"type": "string"},
                    "example": _STREAM_EXAMPLE,
                }
            },
        },
        **_ERROR_RESPONSES,
    },
)
async def estimate_stream(
    request: EstimationRequest,
    settings: Settings = Depends(settings_dependency),
) -> EventSourceResponse:
    """Stream the estimation for the request's transcription."""
    try:
        # Eager checks and the cache lookup (Redis I/O) run in the threadpool.
        stream = await run_in_threadpool(
            stream_estimation,
            request.transcription,
            settings,
            use_examples=request.use_examples,
            evaluate=request.evaluate,
            provider=request.provider,
            model=request.model,
            use_cache=request.use_cache,
        )
        # Wait for the first delta: until then, every failure is a normal HTTP error.
        first = await run_in_threadpool(next, stream, _END)
    except LLMServiceError as e:
        raise _to_http_exception(e) from e
    return EventSourceResponse(_events(stream, first))


async def _events(stream: EstimationStream, first: object) -> AsyncIterator[ServerSentEvent]:
    """The SSE events of a started stream. sse-starlette stops this generator when the client
    disconnects; the `finally` then closes the estimation stream (provider stream closed,
    `estimation_cancelled` logged, nothing cached). Each delta is pulled in the threadpool and
    that call is not abandoned on cancellation, so `close()` never runs while `next()` does."""
    try:
        delta = first
        while delta is not _END:
            yield ServerSentEvent(TokenEvent(text=delta).model_dump_json(), event="token")
            delta = await run_in_threadpool(next, stream, _END)
        done = EstimationResponse.from_result(stream.result)
        yield ServerSentEvent(done.model_dump_json(), event="done")
    except LLMServiceError as e:
        yield ServerSentEvent(_stream_error(e).model_dump_json(), event="error")
    except Exception as e:  # noqa: BLE001 - logged with its traceback, sent as a generic error
        yield ServerSentEvent(_internal_stream_error(e).model_dump_json(), event="error")
    finally:
        with anyio.CancelScope(shield=True):
            await run_in_threadpool(stream.close)
