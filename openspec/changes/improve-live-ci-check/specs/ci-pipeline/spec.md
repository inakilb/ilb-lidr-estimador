# Spec

## MODIFIED Requirements

### Requirement: Optional live check

The workflow SHALL offer a live check that runs only when started manually with the `live` input enabled. It SHALL NOT run on pushes or pull requests. It SHALL use the `ANTHROPIC_API_KEY` repository secret, run the service with `APP_ENV=production` (JSON logs), and send `transcripciones/curso-landing.json` to it.

A checker script, `scripts/check_live_estimation.py`, SHALL then verify the response, the evaluation and the server log, and fail the job with a message naming the problem when:

- the response is not 200, has an empty `estimation`, or lacks the `X-Request-ID` header;
- `validation` is missing or null, `validation.is_estimation` is false, or `validation.score` is below `min_score`, a workflow input that defaults to `0.8`;
- a server log line after uvicorn's own startup lines is not JSON;
- there is not exactly one `estimation_generated` event whose `request_id` equals the response's `X-Request-ID`, with `provider_request_id`, `cost_usd` and `llm_duration_ms`;
- there is no `estimation_evaluated` event;
- the API key or the transcription text appears in the server log.

A score at or above `min_score` but below 1.0 SHALL pass with a GitHub warning annotation listing the evaluation issues.

The checker SHALL write a job summary with the model, the model snapshot, the token counts, the cost, the LLM duration, the score, the failed checks, the request ID and the provider request ID. The server log SHALL always be printed, whether the job passes or fails.

#### Scenario: Not run automatically

- **WHEN** the workflow is triggered by a push or a pull request
- **THEN** the live check is skipped

#### Scenario: Manual live run

- **WHEN** the workflow is dispatched manually with `live` enabled and the secret configured
- **THEN** the live check gets a 200 response with a non-empty estimation and a passing evaluation, finds the JSON events with the same request ID as the response header, and writes the job summary

#### Scenario: Evaluation below the minimum

- **WHEN** the live estimation's `validation.score` is below `min_score`, or `is_estimation` is false
- **THEN** the job fails and the message lists the score and the evaluation issues

#### Scenario: Imperfect but acceptable estimation

- **WHEN** the score is at least `min_score` but below 1.0
- **THEN** the job passes and a warning annotation lists the evaluation issues

#### Scenario: Log problems detected

- **WHEN** the server log has a non-JSON line after startup, lacks the `estimation_generated` event for the response's request ID, or contains the API key or the transcription text
- **THEN** the job fails with a message naming the problem

## ADDED Requirements

### Requirement: Live checker tested offline

`tests/test_live_check.py` SHALL exercise `scripts/check_live_estimation.py` with synthetic responses, headers and logs, with no network and no keys. It SHALL cover a passing run (including the job summary) and each failure condition of the live check.

#### Scenario: Checker regression caught offline

- **WHEN** the checker stops detecting one of the failure conditions, for example a log line that contains the API key
- **THEN** `uv run pytest` fails
