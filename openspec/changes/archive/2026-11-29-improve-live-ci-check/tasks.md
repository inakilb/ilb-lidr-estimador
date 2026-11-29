# Tasks

## 1. Checker script

- [x] 1.1 Create `scripts/check_live_estimation.py` (standard library only): arguments `--status`, `--body`, `--headers`, `--log`, `--transcription`, `--min-score`; reads `ANTHROPIC_API_KEY` from the environment; `main(argv) -> int`
- [x] 1.2 Response checks: status 200, non-empty `estimation`, `X-Request-ID` header (case-insensitive)
- [x] 1.3 Evaluation checks: `validation` present, `is_estimation` true, `score >= min_score` (0 to 1, validated); `::warning` annotation with the issues when the score is below 1.0 but passes
- [x] 1.4 Log checks: JSON after the first JSON line; exactly one `estimation_generated` with the response's request ID and `provider_request_id`, `cost_usd`, `llm_duration_ms`; one `estimation_evaluated` for that request; neither the key nor the transcription text in the raw log
- [x] 1.5 Report: every failure listed, exit 1 if any; a Markdown summary table (model, snapshot, tokens, cost, LLM duration, score, failed checks, request ID, provider request ID) appended to `GITHUB_STEP_SUMMARY`, or printed when it is not set

## 2. Workflow

- [x] 2.1 `.github/workflows/ci.yml`: a `min_score` input (string, default `"0.8"`); the live job with `APP_ENV: production`; the estimate step saves the headers (`curl -D`) and calls the checker; "Server log" with `if: always()`; header comment updated
- [x] 2.2 `.dockerignore`: exclude `scripts/`

## 3. Tests

- [x] 3.1 `tests/test_live_check.py`: a good run passes and writes the summary; a 0.9 score passes with a warning
- [x] 3.2 Each failure condition fails with a message naming it (status, empty estimation, missing header, missing or null validation, not an estimation, low score, non-JSON line after startup, missing or duplicated `estimation_generated`, request ID mismatch, missing provider fields, missing `estimation_evaluated`, key in the log, transcription in the log, invalid `min_score`)
- [x] 3.3 Run `uv run pytest`, `ruff check` and `ruff format --check`: all pass

## 4. Verification

- [x] 4.1 Local end-to-end run (live, about $0.01): start the service with `APP_ENV=production`, post `curso-landing.json` with `curl -D`, run the checker on the real files; it passes and prints the summary
- [x] 4.2 After the push, you run the live job on GitHub: it passes, the summary table appears on the run page, and the server log step shows JSON events

## 5. Documentation

- [x] 5.1 README "Prueba en vivo": what is checked, the `min_score` input, the warning annotations, the job summary
- [x] 5.2 CLAUDE.md: `scripts/` in the architecture block and the live job description
