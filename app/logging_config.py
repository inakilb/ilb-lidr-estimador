"""Structured logging with structlog, on top of the standard library's `logging`.

Every log line is one event with fields. structlog events and plain `logging` records
(uvicorn, the Anthropic and OpenAI SDKs) go through the same processors and renderer:

- `APP_ENV=production`: one JSON object per line;
- any other environment: structlog's human-readable console output (colours on a TTY only).

Fields on every event: `timestamp` (ISO 8601, UTC), `level`, `logger`, `event`, plus
`request_id` while a request is handled (bound by `app.middleware.RequestIDMiddleware`).

Usage in the application modules:

    from app.logging_config import get_logger
    log = get_logger(__name__)
    log.info("estimation_generated", model=model, cost_usd=cost)

Rule: never log API keys or the transcription text; lengths, counts, models, tokens,
costs and evaluation results are fine.
"""

import logging
import sys
from typing import TextIO

import structlog

# Levels: our `app.*` loggers follow LOG_LEVEL; everything else stays at WARNING.
THIRD_PARTY_LEVEL = logging.WARNING
# LiteLLM attaches its own stream handler to these loggers at import (and lets them propagate
# too): their handlers are removed so they render once, through the shared formatter.
LITELLM_LOGGERS = ("LiteLLM", "LiteLLM Router", "LiteLLM Proxy")
# uvicorn's own loggers are routed to the root handler; its access log is replaced by the
# middleware's `request_completed` event.
UVICORN_LOGGERS = ("uvicorn", "uvicorn.error")
UVICORN_ACCESS_LOGGER = "uvicorn.access"

# Processors applied to structlog events and to plain `logging` records alike.
SHARED_PROCESSORS: list[structlog.typing.Processor] = [
    structlog.contextvars.merge_contextvars,
    structlog.stdlib.add_logger_name,
    structlog.stdlib.add_log_level,
    structlog.processors.TimeStamper(fmt="iso", utc=True),
    structlog.processors.StackInfoRenderer(),
]


class _AppHandler(logging.StreamHandler):
    """The root handler installed by `configure_logging` (marked so it can be replaced)."""


def _configure_structlog() -> None:
    """Send structlog events into the standard library, rendered by `_AppHandler`'s formatter."""
    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            *SHARED_PROCESSORS,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.stdlib.ProcessorFormatter.wrap_for_formatter,
        ],
        logger_factory=structlog.stdlib.LoggerFactory(),
        wrapper_class=structlog.stdlib.BoundLogger,
        cache_logger_on_first_use=False,
    )


# Done on import, so events reach `logging` (and pytest's caplog) even before startup.
_configure_structlog()


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    """A structlog logger backed by the standard-library logger `name` (e.g. `app.main`)."""
    return structlog.stdlib.get_logger(name)


def build_formatter(app_env: str, stream: TextIO) -> structlog.stdlib.ProcessorFormatter:
    """JSON in production, console otherwise; tracebacks rendered into the event."""
    if app_env == "production":
        renderer: structlog.typing.Processor = structlog.processors.JSONRenderer()
    else:
        renderer = structlog.dev.ConsoleRenderer(colors=_is_tty(stream))
    return structlog.stdlib.ProcessorFormatter(
        foreign_pre_chain=SHARED_PROCESSORS,
        processors=[
            structlog.stdlib.ProcessorFormatter.remove_processors_meta,
            structlog.processors.format_exc_info,
            renderer,
        ],
    )


def configure_logging(app_env: str, log_level: str, *, stream: TextIO | None = None) -> None:
    """Install the structured handler on the root logger and set the levels. Idempotent.

    Only the handler installed by a previous call is replaced, so other handlers (such as
    pytest's log capture) keep working.
    """
    stream = stream or sys.stdout
    _configure_structlog()

    root = logging.getLogger()
    for handler in [h for h in root.handlers if isinstance(h, _AppHandler)]:
        root.removeHandler(handler)
    handler = _AppHandler(stream)
    handler.setFormatter(build_formatter(app_env, stream))
    root.addHandler(handler)
    root.setLevel(THIRD_PARTY_LEVEL)

    logging.getLogger("app").setLevel(log_level)
    for name in LITELLM_LOGGERS:
        litellm_logger = logging.getLogger(name)
        litellm_logger.handlers.clear()
        litellm_logger.setLevel(THIRD_PARTY_LEVEL)
        litellm_logger.propagate = True
    for name in UVICORN_LOGGERS:
        uvicorn_logger = logging.getLogger(name)
        uvicorn_logger.handlers.clear()
        uvicorn_logger.propagate = True
    access = logging.getLogger(UVICORN_ACCESS_LOGGER)
    access.handlers.clear()
    access.disabled = True


def _is_tty(stream: TextIO) -> bool:
    try:
        return stream.isatty()
    except (AttributeError, ValueError):
        return False
