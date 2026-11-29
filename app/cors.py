"""CORS configured by `CORS_ALLOWED_ORIGINS` (browser-only; it is not access control).

CORS decides which *browser pages* on other origins may read the API's responses. It does
not stop curl, scripts or servers from calling the API.

The middleware reads the settings on each request (`get_settings()` is cached), not when
the app is imported, so the app still starts when the configuration is invalid and
`/health` reports it as `degraded`. It builds Starlette's `CORSMiddleware` once per
settings object and passes requests through unchanged when:

- no origins are configured (the default: CORS off), or
- the settings are invalid.

Only the origins are configurable; the rest follows what the API actually uses.
"""

from pydantic import ValidationError
from starlette.middleware.cors import CORSMiddleware
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import Settings, get_settings
from app.middleware import REQUEST_ID_HEADER

ALLOWED_METHODS = ["GET", "POST"]
ALLOWED_HEADERS = ["Content-Type", REQUEST_ID_HEADER]
EXPOSED_HEADERS = [REQUEST_ID_HEADER]
PREFLIGHT_MAX_AGE_SECONDS = 600


class ConfigurableCORSMiddleware:
    def __init__(self, app: ASGIApp) -> None:
        self.app = app
        self._settings: Settings | None = None
        self._cors: ASGIApp | None = None

    def _cors_for(self, settings: Settings) -> ASGIApp | None:
        """The CORS middleware for these settings (rebuilt only when the settings change)."""
        if settings is not self._settings:
            self._settings = settings
            self._cors = (
                CORSMiddleware(
                    self.app,
                    allow_origins=settings.cors_allowed_origins,
                    allow_methods=ALLOWED_METHODS,
                    allow_headers=ALLOWED_HEADERS,
                    expose_headers=EXPOSED_HEADERS,
                    allow_credentials=False,
                    max_age=PREFLIGHT_MAX_AGE_SECONDS,
                )
                if settings.cors_allowed_origins
                else None
            )
        return self._cors

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        try:
            cors = self._cors_for(get_settings())
        except ValidationError:
            cors = None  # invalid configuration: no CORS headers, /health reports it
        await (cors or self.app)(scope, receive, send)
