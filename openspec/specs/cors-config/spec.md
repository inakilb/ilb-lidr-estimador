# Spec

## Purpose

Defines configurable CORS: the `CORS_ALLOWED_ORIGINS` origin list (format, validation, off by default, no wildcards), the CORS headers sent only to allowed origins (fixed methods and headers, no credentials), the lazy setup that keeps the app starting with an invalid value, and the documented browser-only scope (CORS is not access control).

## Requirements

### Requirement: Allowed origins setting

The settings SHALL read `CORS_ALLOWED_ORIGINS`, a comma-separated list of origins, empty by default. Each entry, after trimming spaces, SHALL be `http://` or `https://` followed by a host and an optional port, with no path, query or trailing slash. A `*` entry, or any entry that doesn't match that format, SHALL make loading the settings fail, with an error that names `CORS_ALLOWED_ORIGINS` and the offending entry.

#### Scenario: List parsed

- **WHEN** `CORS_ALLOWED_ORIGINS=https://app.example.com, http://localhost:5173`
- **THEN** the settings expose the origins `https://app.example.com` and `http://localhost:5173`

#### Scenario: Wildcard rejected

- **WHEN** `CORS_ALLOWED_ORIGINS=*`
- **THEN** loading the settings fails with an error mentioning `CORS_ALLOWED_ORIGINS`

#### Scenario: Malformed origin rejected

- **WHEN** `CORS_ALLOWED_ORIGINS=app.example.com` (no scheme) or `https://app.example.com/` (trailing slash)
- **THEN** loading the settings fails with an error naming that entry

### Requirement: CORS headers for allowed origins only

When origins are configured, the API SHALL answer browser requests and preflights from those origins with CORS headers:

- `Access-Control-Allow-Origin` set to the request's origin;
- allowed methods `GET` and `POST`;
- allowed request headers `Content-Type` and `X-Request-ID`;
- exposed response header `X-Request-ID`;
- no `Access-Control-Allow-Credentials`;
- a preflight max age of 600 seconds.

Requests from origins not in the list SHALL receive no `Access-Control-Allow-Origin` header. When the list is empty, no CORS headers SHALL be sent at all.

#### Scenario: Preflight from an allowed origin

- **WHEN** `CORS_ALLOWED_ORIGINS=https://app.example.com` and a preflight `OPTIONS /api/v1/estimate` arrives from that origin, asking for `POST` with `Content-Type`
- **THEN** the response allows that origin, `POST` and `Content-Type`, with max age 600 and no credentials header

#### Scenario: Request from another origin

- **WHEN** a request arrives with `Origin: https://evil.example` while only `https://app.example.com` is allowed
- **THEN** the response has no `Access-Control-Allow-Origin` header

#### Scenario: CORS off by default

- **WHEN** `CORS_ALLOWED_ORIGINS` is empty and a request arrives with any `Origin`
- **THEN** the response has no CORS headers

### Requirement: Startup unaffected by configuration

The CORS middleware SHALL read the settings when handling the first request, not when the application is imported or started. If the settings are invalid, it SHALL pass requests through without CORS headers, so the application still starts and `/health` reports `degraded`.

#### Scenario: Invalid CORS setting

- **WHEN** `CORS_ALLOWED_ORIGINS=*` and a client requests `GET /health`
- **THEN** the response is 200 with `status` `degraded` and a `detail` naming `CORS_ALLOWED_ORIGINS`

### Requirement: Browser-only scope documented

The README SHALL state that CORS only controls which browser pages can read responses, that it does not restrict non-browser clients, and that access control (an API key or network rules) is not part of this feature.

#### Scenario: Non-browser client unaffected

- **WHEN** a client without an `Origin` header (curl, a server) calls the API
- **THEN** the response is the same with or without CORS configured
