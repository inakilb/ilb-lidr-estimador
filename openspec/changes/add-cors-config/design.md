# Design

## Context

- **Settings:** `app/config.py` defines `Settings` (pydantic-settings 2.16) and `get_settings()`, cached with `lru_cache`. Configuration errors are turned into readable text by `describe_config_error`, which names the variables. `/health` reports `degraded` with that text instead of failing, and the app starts even when the configuration is invalid.
- **Middleware:** FastAPI 0.165 and Starlette 1.10, whose `CORSMiddleware` ships with FastAPI. The app adds no middleware today. `add-structured-logging` adds a request ID middleware and the `X-Request-ID` header.
- **No browser frontend exists yet.** Swagger at `/docs` is served by the API itself, same origin, so it needs no CORS.
- **The course's `session_2`** uses `allow_origins=["*"]` with `allow_credentials=True`. That is not only permissive: with credentials, browsers refuse a literal `*`, so Starlette reflects the request's origin instead, which opens the API to every site.

## Goals / Non-Goals

**Goals:**

- Let a known browser frontend call the API from another origin, configured per environment through `.env`.
- Safe by default: off unless origins are listed, never a wildcard, no credentials.
- Keep the app's "starts even with invalid configuration" behavior.

**Non-Goals:**

- Access control. CORS doesn't stop non-browser clients. An API key or network rules are deferred to a future change.
- Wildcard or regex origins (`https://*.example.com`). They can be added later if a real need appears.
- Cookies or credentials.

## Decisions

- **The setting is a comma-separated string, parsed into a list.**
  - `cors_allowed_origins: Annotated[list[str], NoDecode] = []` with a `field_validator(mode="before")` that splits on commas, trims spaces and drops empty entries.
  - `NoDecode` stops pydantic-settings from expecting JSON (`["a","b"]`) for list fields, so `.env` stays readable: `CORS_ALLOWED_ORIGINS=https://a.example,http://localhost:5173`.
  - Each entry must match `^https?://[A-Za-z0-9.-]+(:\d{1,5})?$`. `*` gets its own message ("wildcard origins are not allowed; list each origin"). Errors raise `ValueError`, so `describe_config_error` names `CORS_ALLOWED_ORIGINS` like any other variable.
  - Duplicates are removed, keeping the order.
  - Alternative: a plain `str` field with a property. Rejected, because the validated list is what the rest of the code needs and the errors surface through the existing configuration-error path.
- **The middleware is built lazily, in `app/cors.py`.**
  - `ConfigurableCORSMiddleware(app)` is a small ASGI middleware. On each request it calls `get_settings()`, which is cached, so it costs a dictionary lookup.
  - When the settings object changes, it builds a Starlette `CORSMiddleware` with the configured origins. That is once in production, and again only when tests clear the cache.
  - If loading the settings raises `ValidationError`, or the list is empty, it passes the request straight through.
  - Reason: `add_middleware` at import time would need the settings before `lifespan`, which would break the "app starts with invalid configuration" requirement and make tests depend on import order.
  - The `CORSMiddleware` arguments are fixed in code:
    - `allow_origins=<list>`;
    - `allow_methods=["GET", "POST"]`;
    - `allow_headers=["Content-Type", "X-Request-ID"]`;
    - `expose_headers=["X-Request-ID"]`;
    - `allow_credentials=False`;
    - `max_age=600`.

    Only the origins are configurable. The rest follows what the API actually uses, so a change there is a code review, not an environment variable.
- **Middleware order:** the request ID middleware stays outermost, so preflights also get a request ID and a `request_completed` event. CORS sits inside it. Starlette's last added middleware is outermost, so `main.py` adds CORS first, then the request ID middleware. A test pins this order.
- **Tests** (`tests/test_cors.py`):
  - parsing (list, spaces, duplicates, empty);
  - rejections (`*`, no scheme, a trailing slash, a path, `ftp://`), with the variable in the error;
  - a preflight from an allowed origin (exact headers, no credentials header, max age);
  - a request from a disallowed origin, and the default off state;
  - invalid configuration: `/health` is `degraded` and names the variable, with no CORS headers;
  - a request without `Origin` is identical with and without configuration.

  Every test uses the existing isolated settings fixtures and clears the `get_settings` cache.

## Risks / Trade-offs

- [Someone reads "CORS" as security and exposes the API publicly] → The README states the browser-only scope next to the variable, and the API key is saved as the next production change.
- [A disallowed origin's browser shows a CORS error that looks like an API failure] → Documented: the request may still reach the server, but the browser hides the response.
- [Lazy setup means a typo in production shows up as `degraded` health, not a failed startup] → Consistent with the other settings. The Docker health check requires `status == ok`, so the container becomes unhealthy and the problem surfaces.
- [Depends on `add-structured-logging` for `X-Request-ID`] → Apply that change first. If the order changes, drop the header from the allowed and exposed lists.
