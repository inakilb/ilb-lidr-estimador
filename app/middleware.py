"""Request ID middleware (pure ASGI, so responses are not buffered).

For every HTTP request:

- the request ID is the incoming `X-Request-ID` header when it is a safe value (1-64
  letters, digits, `-`, `_` or `.`), otherwise a new UUID4;
- it is bound to the structlog context, so every event logged while handling the request
  carries `request_id`, and returned in the `X-Request-ID` response header;
- an exception no handler mapped is logged once as `unhandled_exception` (with traceback)
  and answered with a generic 500 that still carries the header;
- one `request_completed` event records method, path, status code and duration.

Starlette's own server-error handler sits outside user middleware, so unexpected
exceptions are handled here: that way the 500 still gets the header and the event still
has the request ID.
"""

import json
import re
import time
import uuid

import structlog
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.logging_config import get_logger

log = get_logger(__name__)

REQUEST_ID_HEADER = "X-Request-ID"
_HEADER_KEY = REQUEST_ID_HEADER.lower().encode("latin-1")
_SAFE_REQUEST_ID = re.compile(r"[A-Za-z0-9._-]{1,64}")
INTERNAL_ERROR_BODY = json.dumps({"detail": "Internal server error."}).encode()


def resolve_request_id(incoming: str | None) -> str:
    """Use the client's request ID if it is safe to log and echo; otherwise a new UUID4."""
    if incoming and _SAFE_REQUEST_ID.fullmatch(incoming):
        return incoming
    return str(uuid.uuid4())


class RequestIDMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        incoming = dict(scope["headers"]).get(_HEADER_KEY)
        request_id = resolve_request_id(incoming.decode("latin-1") if incoming else None)
        header = (_HEADER_KEY, request_id.encode("latin-1"))
        structlog.contextvars.clear_contextvars()
        structlog.contextvars.bind_contextvars(request_id=request_id)

        status_code = 500
        response_started = False
        start = time.perf_counter()

        async def send_with_request_id(message: Message) -> None:
            nonlocal status_code, response_started
            if message["type"] == "http.response.start":
                status_code = message["status"]
                response_started = True
                message["headers"] = [*message.get("headers", []), header]
            await send(message)

        try:
            await self.app(scope, receive, send_with_request_id)
        except Exception:
            log.exception("unhandled_exception", method=scope["method"], path=scope["path"])
            if response_started:
                raise  # too late to answer; let the server close the connection
            status_code = 500
            await send(
                {
                    "type": "http.response.start",
                    "status": 500,
                    "headers": [
                        (b"content-type", b"application/json"),
                        (b"content-length", str(len(INTERNAL_ERROR_BODY)).encode()),
                        header,
                    ],
                }
            )
            await send({"type": "http.response.body", "body": INTERNAL_ERROR_BODY})
        finally:
            log.info(
                "request_completed",
                method=scope["method"],
                path=scope["path"],
                status_code=status_code,
                duration_ms=round((time.perf_counter() - start) * 1000, 1),
            )
            structlog.contextvars.clear_contextvars()
