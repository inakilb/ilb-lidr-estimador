# Design

## Context

- **The live job today** (`.github/workflows/ci.yml`, job `live`) runs only on `workflow_dispatch` with the `live` input enabled. It uses the `ANTHROPIC_API_KEY` secret with `LLM_PROVIDER=anthropic` and `LOG_LEVEL=INFO`, starts uvicorn with its output in `server.log`, and posts `transcripciones/curso-landing.json`. Inline Python then asserts a 200 and a non-empty estimation and prints the body. `server.log` is printed only on failure.
- **The service now provides:**
  - `validation` in every response (`is_estimation`, `score`, `checks`, `issues`);
  - JSON logs when `APP_ENV=production`, with the `estimation_generated` event (`provider_request_id`, `model_snapshot`, the tokens, `cost_usd`, `llm_duration_ms`) and `estimation_evaluated`;
  - an `X-Request-ID` header that matches the `request_id` in the logs.
- **The first two lines of `server.log`** come from uvicorn before the app configures logging (`INFO:     Started server process`, `INFO:     Waiting for application startup.`), so they are plain text.
- **GitHub Actions:** `GITHUB_STEP_SUMMARY` is a file whose Markdown appears on the run page; a `::warning::` line on stdout creates an annotation. Secrets are masked in logs, but masking happens when the log is displayed, so it doesn't prove the app never wrote the key.
- **Earlier live runs** of `curso-landing.json` scored 1.0 every time. The real outputs kept as test fixtures score between 0.818 and 1.0.

## Goals / Non-Goals

**Goals:**

- Catch a real-model regression (wrong format, wrong totals, not an estimation) in the manual live run.
- Check the real logs: JSON, request ID correlation, provider metadata, cost, secrecy.
- Make the result readable from the run page.
- Keep the checker testable offline.

**Non-Goals:**

- Running live checks automatically, or on several transcriptions or providers. The cost and the flakiness of a nondeterministic model stay opt-in.
- Comparing the estimation's figures with expected values. The model's estimate varies between runs, while the evaluation's rules don't.
- OpenAI in the live job: there is no OpenAI repository secret. A provider input can be added later the same way.

## Decisions

- **A script instead of inline Python in YAML.**
  - Found during implementation: the script uses `from __future__ import annotations`, so it also runs on an older system `python3` (this machine has 3.8). The runner's Python is newer, but the script shouldn't depend on it.
  - `scripts/check_live_estimation.py`, standard library only, runs with `python3 scripts/check_live_estimation.py --status <code> --body estimate.json --headers headers.txt --log server.log --transcription transcripciones/curso-landing.json --min-score <input>`.
  - It reads the API key from the environment (`ANTHROPIC_API_KEY`), never from an argument, so it doesn't appear in the command line.
  - Each check that fails adds a message; the script prints them all, and exits 1 if there are any, so one run shows every problem at once.
  - Alternative: keep growing the heredoc in the workflow. Rejected: it can't be tested offline, and YAML indentation makes it fragile.
- **`min_score` as a workflow input,** with string type and default `"0.8"`. The script validates it as a number from 0 to 1.
  - Why 0.8: it fails a real regression (two or more failed checks out of 11 is ≤ 0.818, and a broken template fails several at once) but tolerates one small slip. The reason is that a single failed check out of 10–11 applicable ones still scores 0.9 or more.
  - A score between `min_score` and 1.0 passes with `::warning title=Live estimation evaluation::<issues>`.
  - Alternative: require 1.0. Rejected: the model is nondeterministic, and a single rounding slip would fail a manual run that cost money.
- **Log checks:**
  - **Plain-text lines are allowed only before the first JSON line,** which covers uvicorn's pre-startup messages. After that, every non-empty line must parse as a JSON object.
  - **Exactly one `estimation_generated` event with the response's request ID.** The request ID is read from the response headers, saved with `curl -D headers.txt` and matched case-insensitively. That event must have `provider_request_id` (non-empty), a number `cost_usd`, and a number `llm_duration_ms`.
  - **One `estimation_evaluated` event with the same request ID.**
  - **Secrecy:** the raw text of `server.log` must contain neither the key from the environment (when set) nor the transcription text, read from the transcription file and trimmed. This is checked on the file, not on GitHub's masked display.
    - Found during implementation: structlog's `JSONRenderer` escapes non-ASCII characters (`Reunión` is written `Reuni\u00f3n`), so searching only the raw file would miss a leaked Spanish transcription. The checker also searches the decoded strings of every JSON event. It looks for the whole transcription (whitespace normalized) and for its first 40 characters, so a truncated leak, such as a preview, is caught too.
- **Job summary:** when `GITHUB_STEP_SUMMARY` is set, a Markdown table is appended with the values from `estimation_generated` and `validation`, plus a pass or fail line. Locally, without the variable, the table goes to stdout.
- **Workflow changes:**
  - the live job's env adds `APP_ENV: production`;
  - the estimate step uses `curl -D headers.txt` and passes `${{ inputs.min_score }}` to the script;
  - "Server log" runs with `if: always()`.

  The other two jobs are unchanged.
- **Tests:** `tests/test_live_check.py` imports the script as a module (via `importlib`, from `scripts/`) and calls its `main(argv)` with files written to `tmp_path`.
  - It starts from a good run (body, headers and a JSON log modelled on the real live output), then breaks one thing per case: status 502, empty estimation, no header, null validation, `is_estimation` false, score 0.7, a non-JSON line after startup, a missing or duplicated `estimation_generated`, a mismatched request ID, no `provider_request_id`, no `estimation_evaluated`, the key in the log, the transcription in the log, and an invalid `min_score`.
  - It checks the summary file and the warning annotation for a 0.9 score.

## Risks / Trade-offs

- [A good model run scores below 0.8 now and then] → The threshold is an input: rerun with a lower one, or investigate. The warning annotations show drift before it reaches the threshold.
- [uvicorn changes its pre-startup lines] → They are allowed as long as they come before the first JSON line, so their wording doesn't matter.
- [The checker drifts from the service's event names] → The tests use the same event and field names as the service, and the service's own logging tests pin them. A rename would fail both.
- [`scripts/` is outside the course layout] → Extras are allowed, as with `transcripciones/`. `.dockerignore` keeps it out of the image.
