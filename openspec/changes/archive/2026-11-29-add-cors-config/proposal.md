# Proposal

## Why

A browser frontend served from another origin (for example a React app at `app.example.com` calling the API at `api.example.com`) can only read the API's responses if the API allows that origin through **CORS**. In production the allowed origins must be an explicit list, never `*`. The course's `session_2` opens CORS to everyone (`allow_origins=["*"]` with `allow_credentials=True`), which the branch comparison flagged as something not to copy.

CORS is a **browser** policy, not access control. It doesn't stop curl, Postman, scripts or servers from calling the API. Restricting who can use the API (an API key, network rules, rate limiting) is deferred to a future change.

## What Changes

- **A new setting, `CORS_ALLOWED_ORIGINS`:** a comma-separated list of origins (`https://app.example.com,http://localhost:5173`).
  - **Empty by default:** no CORS headers are sent, so only same-origin browser pages (like Swagger at `/docs`) can call the API.
  - Each origin must be `scheme://host[:port]` with `http` or `https`, no path and no trailing slash. **`*` is rejected**, and an invalid value is a configuration error naming the variable, like the other settings.
- **CORS middleware driven by the setting.** When origins are configured, browsers from those origins get the CORS headers:
  - allowed methods `GET` and `POST`;
  - allowed request headers `Content-Type` and `X-Request-ID`;
  - the exposed response header `X-Request-ID`;
  - **no credentials** (the API uses no cookies);
  - a preflight cache of 10 minutes.

  Any other origin gets no CORS headers, so its browser blocks the response.
- **Lazy setup:** the middleware reads the settings on the first request, not when the module is imported, so the app keeps starting (and `/health` keeps reporting `degraded`) when the configuration is invalid.
- **`.env.example`** gets `CORS_ALLOWED_ORIGINS=` with a comment, and the README explains what CORS does and **does not** protect.

## Capabilities

### New Capabilities

- `cors-config`: configurable CORS: origin list format and validation, default off, the headers and methods allowed, and the browser-only scope.

### Modified Capabilities

- `app-config`: "Settings loaded from environment and .env" and "Environment template and ignored secrets file" now include a seventh variable, `CORS_ALLOWED_ORIGINS`.

## Impact

- Changed: `app/config.py` (setting and validation), `app/main.py` (middleware), `.env.example`, `tests/test_structure.py` (seven variables), README.md, CLAUDE.md.
- New: `app/cors.py` (the lazy middleware), `tests/test_cors.py`.
- No new dependencies: Starlette's `CORSMiddleware` ships with FastAPI.
- With the default (empty), the HTTP behavior is unchanged.
- Order: apply after `add-structured-logging`, which introduces the `X-Request-ID` header exposed here.
