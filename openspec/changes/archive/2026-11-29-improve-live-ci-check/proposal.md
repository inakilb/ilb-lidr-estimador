# Proposal

## Why

The manual live job in CI (`Actions → CI → Run workflow → live`) only checks that `POST /api/v1/estimate` returns 200 with a non-empty `estimation`. Since then the service has gained an automatic evaluation (`validation`) and structured logs with a request ID, and the live job uses neither:

- **A model regression goes unnoticed:** an answer that ignores the template, gets the totals wrong or is not an estimation at all still passes, as long as it is text.
- **The real logs are never checked.** The JSON events, the request ID shared between the response header and the logs, the provider request ID and the cost are only tested offline with fake clients. The live run is the one place where they meet the real SDK.
- **The results are hard to read.** The model, cost and score are buried in the step output, and the server log is shown only when the job fails.

## What Changes

- **The live job runs with `APP_ENV=production`,** so the server writes JSON log lines, and the server log is always shown in its own step.
- **A checker script, `scripts/check_live_estimation.py`,** replaces the inline Python in the workflow. It reads the response body, the response headers and the server log, then checks:
  - **the response:** HTTP 200, a non-empty `estimation`, the `X-Request-ID` header;
  - **the evaluation:** `validation` is present, `is_estimation` is true, and `score` reaches a minimum (a new `min_score` workflow input, default `0.8`). A score below 1.0 that still passes adds a GitHub **warning** annotation listing the issues, so drift is visible without failing the job;
  - **the logs:**
    - every line after uvicorn's own startup lines is JSON;
    - there is exactly one `estimation_generated` event, carrying the response's `X-Request-ID`, a `provider_request_id`, `cost_usd` and `llm_duration_ms`;
    - there is one `estimation_evaluated` event;
    - neither the API key nor the transcription text appears anywhere in the log.
- **A job summary.** The script writes a table to the GitHub job summary: model and snapshot, tokens, cost, LLM duration, score, failed checks, request ID and provider request ID. The run page then shows the result at a glance, without opening the step logs.
- **Offline tests for the checker** (`tests/test_live_check.py`), with synthetic responses and logs: it passes on a good run and fails, with a clear message, on each problem above. The checker can then change without spending money on a live run.
- **Docs:** README "Prueba en vivo" describes the new checks, the `min_score` input and the summary; CLAUDE.md lists `scripts/`.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ci-pipeline`: "Optional live check" now also checks the evaluation, the structured logs and secrecy, takes a `min_score` input, and writes a job summary. A new requirement, "Live checker tested offline", covers the checker's tests.

## Impact

- Changed: `.github/workflows/ci.yml` (live job: `APP_ENV`, the `min_score` input, the checker call, the server log always shown), README.md, CLAUDE.md.
- New: `scripts/check_live_estimation.py` (standard library only, no new dependency), `tests/test_live_check.py`.
- `scripts/` is an extra folder outside the course layout, like `transcripciones/` and `tests/`. `.dockerignore` keeps it out of the image.
- The cost per live run is unchanged (one estimation, about $0.01). Nothing changes for push and pull-request runs.
