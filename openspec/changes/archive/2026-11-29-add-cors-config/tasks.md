# Tasks

## 1. Configuration

- [x] 1.1 `app/config.py`: `cors_allowed_origins` (`Annotated[list[str], NoDecode]`, default empty) with a before-validator: split on commas, trim, drop empties, deduplicate, reject `*` and malformed origins with a message naming the entry
- [x] 1.2 `.env.example`: add `CORS_ALLOWED_ORIGINS=` with a comment (comma-separated origins, empty = off, never `*`); update `tests/test_structure.py` and `tests/test_config.py` for seven variables

## 2. Middleware

- [x] 2.1 Create `app/cors.py`: `ConfigurableCORSMiddleware`, which builds Starlette's `CORSMiddleware` from the settings lazily (rebuilt when the settings object changes) and passes through when the settings are invalid or the list is empty; fixed methods, headers, exposed header, no credentials, max age 600
- [x] 2.2 `app/main.py`: add it inside the request ID middleware (CORS added first, so the request ID stays outermost)

## 3. Tests

- [x] 3.1 `tests/test_cors.py`: settings parsing and every rejection (with the variable in the error)
- [x] 3.2 Preflight from an allowed origin (exact allowed methods and headers, max age, no credentials), a disallowed origin, off by default, a request without `Origin` unchanged, `X-Request-ID` exposed
- [x] 3.3 Invalid `CORS_ALLOWED_ORIGINS`: the app starts, `/health` is `degraded` naming the variable, no CORS headers; middleware order test
- [x] 3.4 Run `uv run pytest`, `ruff check` and `ruff format --check`: all pass

## 4. Verification

- [x] 4.1 Run the server with `CORS_ALLOWED_ORIGINS=http://localhost:5173`; with curl, send a preflight from that origin and from another, and a plain request without `Origin`; record the response headers
- [x] 4.2 Browser check: from a page served on `localhost:5173` (a `python -m http.server` with a small `fetch` page in the scratchpad, not committed), `fetch` works; from another port it is blocked

## 5. Documentation

- [x] 5.1 README (Spanish): `CORS_ALLOWED_ORIGINS` in the variables table, and a "CORS" section: what it allows, the format, the default off, why never `*`, and that **it is not access control** (curl and servers ignore it; an API key is planned)
- [x] 5.2 CLAUDE.md: the seventh variable in the step 2 table, `app/cors.py` in the architecture block, and the browser-only note
