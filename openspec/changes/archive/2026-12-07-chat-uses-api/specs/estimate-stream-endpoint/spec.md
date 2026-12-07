# Spec

## MODIFIED Requirements

### Requirement: Event protocol

Every event SHALL have an `event` name and a JSON `data` payload:

- `token`: `{"text": "<delta>"}`, one per text delta, in order. Concatenating the `text` values SHALL give the final estimation.
- `done`: the full `EstimationResponse` as JSON, the same fields and values `POST /api/v1/estimate` would return for the result (`estimation`, `model`, `provider`, `usage`, `estimated_cost_usd`, `generated_at`, `use_examples`, `llm_duration_ms`, `first_token_ms`, `validation`, `cache`, `fallback`), with `first_token_ms` set for the streamed call.
- `error`: `{"status_code": <int>, "detail": "<message>", "retryable": <bool>, "reason": "<reason>"}`.

`done` and `error` SHALL be terminal: exactly one of them ends a stream that was not cancelled, and the response closes after it. Keep-alive comments MAY be sent while the provider is silent. Clients SHALL ignore them.

#### Scenario: Text survives newlines

- **WHEN** a delta contains newlines (for example `"| Tarea | Horas |\n|---|---|\n"`)
- **THEN** the `token` event's `data` is one JSON line, and decoding it returns the delta unchanged

#### Scenario: Done carries the full response

- **WHEN** a stream ends normally
- **THEN** the `done` event's data validates as `EstimationResponse`, and its `estimation` equals the concatenated token text

#### Scenario: Nothing after the terminal event

- **WHEN** a `done` or `error` event has been sent
- **THEN** no further event follows and the response ends

#### Scenario: Stream timings in done

- **WHEN** a stream that called the LLM ends normally
- **THEN** the `done` event has `llm_duration_ms` and `first_token_ms` as numbers
