# Proposal

## Why

Level 2 of the session 3 exercise (required) asks for the estimation to appear token by token in the chat instead of all at once. Today the UI waits 5–10 s behind a spinner while `generate_estimation()` gets the whole answer, and then shows it. The service has no streaming path: both providers call the non-streaming API.

## What Changes

- **New `stream_estimation()` in `app/services/llm_service.py`.** It takes the same arguments as `generate_estimation()` (`transcription`, `settings`, `use_examples`, `evaluate`, `model`) and returns an `EstimationStream`:
  - iterating it yields the estimation's text deltas as the provider sends them;
  - when the iteration ends, `stream.result` holds the same `EstimationResult` a non-streaming call would return: tokens, cost, evaluation and model, built by the shared `_build_result()`. A truncated, refused or empty answer raises `IncompleteEstimationError` at the end, as it does today;
  - input, provider and model are checked when it is called, before any network request, with the same errors as `generate_estimation()`;
  - provider errors before or during the stream become `LLMUpstreamError`, as for non-streaming calls.
- **Both providers stream.** Anthropic uses `messages.stream()`. OpenAI uses `chat.completions.create(stream=True, stream_options={"include_usage": True})`. Each provider builds its request once, for both modes, so streaming and non-streaming requests stay identical apart from the streaming flag: same prompt, caching, `max_tokens` and per-model options.
- **Timing.** `EstimationResult` gains `llm_duration_ms` (both modes) and `first_token_ms` (time to the first text delta, streaming only). Both are logged in `estimation_generated`, together with `streamed`. Change 3's sidebar will show them.
- **Cancellation.** If the consumer stops early (the user sends a new message or leaves the page), the provider stream is closed and an `estimation_cancelled` event is logged with everything known at that point: model and snapshot, provider request ID, time to first token, duration, characters received and, for Anthropic, the input-side tokens with `cost_usd_known` (a lower bound of the billed cost). Unknown values, such as output tokens and any OpenAI usage, are logged as null, never estimated. The chat closes the stream in a `finally`, so a new message stops the previous estimation at once. No result is produced.
- **The chat streams.** `streamlit_app.py` renders the answer with `st.write_stream()` in the assistant message, so the estimation appears as it is written. If the stream fails partway, the partial text is replaced by the error message and only the error stays in the history.
- **The HTTP endpoint is unchanged.** `POST /api/v1/estimate` still uses `generate_estimation()` and returns one JSON response.
- **Tests:** fake streaming clients for both SDKs in `tests/helpers.py`, plus service and UI tests for deltas, the final result, incomplete answers, errors before and during the stream, and cancellation.
- **Docs:** README (Servicio LLM, Interfaz de chat, Logs) and CLAUDE.md.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `llm-estimation-service`: a new "Streaming estimation" requirement; "Provider and model selection" registers a stream function next to the generate function for each provider; "Estimation result" adds `llm_duration_ms` and `first_token_ms`.
- `structured-logging`: `estimation_generated` adds `streamed` and `first_token_ms`; a new `estimation_cancelled` event.
- `streamlit-chat`: "One transcription, one estimation" streams the answer with `st.write_stream`; "Errors shown without leaking details" covers a stream that fails partway.

## Impact

- Changed: `app/services/llm_service.py` (request builders shared by both modes, streaming functions, `EstimationStream`, `PROVIDERS` entries, result timing), `streamlit_app.py`, `tests/helpers.py`, `tests/test_llm_service.py`, `tests/test_streamlit_app.py`, `tests/test_logging.py`, README.md, CLAUDE.md.
- API: no change. Response schema, status codes and the `/api/v1/estimate` call path stay as they are, and the new result fields are not added to the response.
- Dependencies: none. Both SDKs already support streaming.
- Cost: unchanged. A streamed estimation is billed like a non-streamed one. A cancelled stream is billed for the tokens generated until it was closed.
