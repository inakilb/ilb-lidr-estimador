"""HTTP client of the estimator API, used by the Streamlit chat (`streamlit_app.py`).

The chat reaches the service only through the API, like any other frontend:

- `GET /api/v1/config`: providers, models, fallback order, whether a cache is configured;
- `GET /api/v1/context`: both system prompts and the CAG examples;
- `POST /api/v1/estimate/stream`: the estimation as Server-Sent Events (`token`, then `done`
  with the full `EstimationResponse`, or `error`).

`ChatSettings` reads only `ESTIMATOR_API_BASE_URL`, `APP_ENV` and `LOG_LEVEL` (from `.env` or
the environment) and ignores every other variable, so the chat process never holds an API key.
`make_http_client()` builds the `httpx.Client`; tests replace it with Starlette's `TestClient`
on the real app.
"""

import json
import re
import uuid
from collections.abc import Iterable, Iterator
from typing import Any, Literal

import httpx
from pydantic import field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

DEFAULT_API_BASE_URL = "http://localhost:8000"
CONFIG_PATH = "/api/v1/config"
CONTEXT_PATH = "/api/v1/context"
STREAM_PATH = "/api/v1/estimate/stream"

# The API sends nothing before the first token, which can take the provider's retries plus the
# fallback providers: the stream's read timeout is well above that.
STREAM_TIMEOUT = httpx.Timeout(150.0, connect=5.0)
GET_TIMEOUT = httpx.Timeout(10.0, connect=5.0)

_BASE_URL_RE = re.compile(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?")


# --------------------------------------------------------------------------- settings


class ChatSettings(BaseSettings):
    """The chat's configuration. Undeclared variables (API keys included) are dropped."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
        hide_input_in_errors=True,
    )

    estimator_api_base_url: str = DEFAULT_API_BASE_URL
    app_env: str = "development"
    log_level: Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"] = "DEBUG"

    @field_validator("log_level", mode="before")
    @classmethod
    def _upper_level(cls, value: object) -> object:
        return value.strip().upper() if isinstance(value, str) else value

    @field_validator("estimator_api_base_url")
    @classmethod
    def _check_base_url(cls, value: str) -> str:
        url = value.strip().rstrip("/")
        if not _BASE_URL_RE.fullmatch(url):
            raise ValueError("must be an http(s)://host[:port] URL, without a path")
        return url


def make_http_client(settings: ChatSettings) -> httpx.Client:
    """The HTTP client for the API at `ESTIMATOR_API_BASE_URL` (tests replace this function)."""
    return httpx.Client(base_url=settings.estimator_api_base_url, timeout=GET_TIMEOUT)


# --------------------------------------------------------------------------- errors


class ApiError(Exception):
    """The API answered with an error: an HTTP error before the stream, or an `error` event.

    `detail` is the API's message, or for a request validation error (422) the list of
    validation errors FastAPI returns. `reason` is set for `error` events.
    """

    def __init__(
        self,
        status_code: int,
        detail: Any,
        *,
        retryable: bool = False,
        reason: str | None = None,
    ):
        super().__init__(detail if isinstance(detail, str) else "Invalid request")
        self.status_code = status_code
        self.detail = detail
        self.retryable = retryable
        self.reason = reason


class ApiUnavailable(Exception):
    """The API could not be reached, or did not answer in time."""

    def __init__(self, base_url: str):
        super().__init__(f"The API is not reachable at {base_url}")
        self.base_url = base_url


def _http_error(response: httpx.Response) -> ApiError:
    try:
        body = response.json()
    except ValueError:
        body = None
    detail = body.get("detail") if isinstance(body, dict) else None
    if detail is None:
        detail = response.text or response.reason_phrase
    return ApiError(response.status_code, detail, retryable=response.status_code == 503)


# --------------------------------------------------------------------------- SSE


def sse_events(lines: Iterable[str]) -> Iterator[tuple[str, Any]]:
    """Parse Server-Sent Event lines into (event, data) pairs, with the JSON data decoded.

    A blank line ends an event; lines starting with `:` are comments (keep-alive pings);
    several `data` lines of one event are joined with newlines, as the SSE format says.
    """
    event, data = "message", []
    for line in lines:
        if not line:
            if data:
                yield event, json.loads("\n".join(data))
            event, data = "message", []
        elif line.startswith(":"):
            continue
        else:
            field, _, value = line.partition(":")
            value = value.removeprefix(" ")
            if field == "event":
                event = value
            elif field == "data":
                data.append(value)
    if data:
        yield event, json.loads("\n".join(data))


# --------------------------------------------------------------------------- client


class EstimationStream:
    """A streamed estimation: iterate it for the text deltas, then read `result`, the `done`
    event's `EstimationResponse` as a dict (None until the stream ends normally).

    `request_id` is the `X-Request-ID` sent with the request. `close()` stops the stream early
    and closes the HTTP response, so the API stops the estimation (it logs it as cancelled).
    Errors are raised from the iteration: `ApiError` or `ApiUnavailable`.
    """

    def __init__(
        self, http: httpx.Client, body: dict[str, Any], params: dict[str, str] | None = None
    ):
        self.request_id = str(uuid.uuid4())
        self.result: dict[str, Any] | None = None
        self._http = http
        self._body = body
        self._params = params or None
        self._deltas = self._events()

    def __iter__(self) -> Iterator[str]:
        return self._deltas

    def close(self) -> None:
        self._deltas.close()

    def _events(self) -> Iterator[str]:
        headers = {"X-Request-ID": self.request_id}
        try:
            with self._http.stream(
                "POST",
                STREAM_PATH,
                json=self._body,
                params=self._params,
                headers=headers,
                timeout=STREAM_TIMEOUT,
            ) as response:
                if response.status_code != 200:
                    response.read()
                    raise _http_error(response)
                for event, data in sse_events(response.iter_lines()):
                    if event == "token":
                        yield data["text"]
                    elif event == "done":
                        self.result = data
                        return
                    elif event == "error":
                        raise ApiError(
                            data["status_code"],
                            data["detail"],
                            retryable=data["retryable"],
                            reason=data["reason"],
                        )
        except httpx.TransportError as e:  # connection refused, timeouts, dropped connection
            raise ApiUnavailable(_base_url(self._http)) from e
        raise ApiError(
            502, "The API closed the stream before the estimation ended.", reason="internal"
        )


class EstimatorClient:
    """The estimator API, over the given `httpx.Client` (its `base_url` is the API's)."""

    def __init__(self, http: httpx.Client):
        self.http = http

    @property
    def base_url(self) -> str:
        return _base_url(self.http)

    def config(self) -> dict[str, Any]:
        """`GET /api/v1/config`: providers, models, fallback order, `cache_enabled`, the prompt
        version and the prompt parameters' values and defaults."""
        return self._get(CONFIG_PATH)

    def context(self, parameters: dict[str, str] | None = None) -> dict[str, Any]:
        """`GET /api/v1/context`: `system_prompts` (with/without examples) for the prompt version
        and parameters given (`prompt_version`, `project_type`, `detail_level`, `output_format`;
        None values and missing ones take the API's defaults) and the `examples` it includes."""
        params = {k: v for k, v in (parameters or {}).items() if v is not None}
        return self._get(CONTEXT_PATH, params=params)

    def stream_estimation(self, description: str, options: dict[str, Any]) -> EstimationStream:
        """Start a streamed estimation (the request is sent when the iteration starts).
        `options` are the prompt parameters (`project_type`, `detail_level`, `output_format`,
        required by the API), the request options (`provider`, `model`, `use_examples`,
        `evaluate`, `use_cache`) and `prompt_version`, sent as a query parameter; None values
        are left out, so the API uses its defaults (or answers 422 for a missing parameter)."""
        options = {name: value for name, value in options.items() if value is not None}
        version = options.pop("prompt_version", None)
        body = {"description": description, **options}
        return EstimationStream(self.http, body, {"prompt_version": version} if version else None)

    def _get(self, path: str, params: dict[str, str] | None = None) -> dict[str, Any]:
        try:
            response = self.http.get(path, params=params or None, timeout=GET_TIMEOUT)
        except httpx.TransportError as e:
            raise ApiUnavailable(self.base_url) from e
        if response.status_code != 200:
            raise _http_error(response)
        return response.json()


def _base_url(http: httpx.Client) -> str:
    return str(http.base_url).rstrip("/")
