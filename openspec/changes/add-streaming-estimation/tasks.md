# Tasks

## 1. Service refactor (no behaviour change)

- [ ] 1.1 Extract `_anthropic_request()` / `_openai_request()` (request kwargs) and `_anthropic_outcome()` / `_openai_outcome()` (stop reason, `incomplete`, normalised usage) from the generate functions
- [ ] 1.2 `CallInfo` gains `streamed` and `first_token_ms`; `EstimationResult` gains `llm_duration_ms` and `first_token_ms` (defaults `None`); `_build_result()` fills them
- [ ] 1.3 `PROVIDERS: dict[str, Provider]` with a frozen `Provider(generate, stream)`; `generate_estimation()` uses `.generate`
- [ ] 1.4 Run the existing suite: all tests pass unchanged, except the ones that replace `PROVIDERS` entries or assert the exact `estimation_generated` field set (updated for the new fields)

## 2. Streaming in the service

- [ ] 2.1 `EstimationStream` (iterable of `str`, `result`, `close()`), wrapping a provider generator whose return value becomes `result`
- [ ] 2.2 `_stream_with_anthropic()`: `messages.stream()` context manager, yield non-empty `text_stream` items, `get_final_message()` → outcome → `_build_result()`; `request_id` from the stream
- [ ] 2.3 `_stream_with_openai()`: `create(stream=True, stream_options={"include_usage": True})`; yield `delta.content`, gather `delta.refusal`, `finish_reason`, `id`, `model`, final `usage`; missing usage → retryable `LLMUpstreamError`; stream closed in `finally`
- [ ] 2.4 Timing (`first_token_ms` at the first delta, `llm_duration_ms` at the end), SDK errors mapped with `_upstream_error()` + `_log_request_failed()` when opening and mid-stream, `GeneratorExit` → `estimation_cancelled` and re-raise: `model_snapshot`, `provider_request_id`, `first_token_ms`, `llm_duration_ms`, `output_chars`; Anthropic input-side usage from `current_message_snapshot.usage` and `cost_usd_known` (input side only), `output_tokens` null; OpenAI token fields and `cost_usd_known` null
- [ ] 2.5 `stream_estimation()`: eager checks (input, provider, model override) as in `generate_estimation()`, returns the `EstimationStream`; docstring lists the errors

## 3. Chat UI

- [ ] 3.1 `streamlit_app.py`: `st.write_stream(stream_estimation(text, settings))` inside the assistant message; store `stream.result.estimation`; `stream.close()` in a `finally` so an interrupted run (new message) closes the provider stream at once; remove the spinner
- [ ] 3.2 Errors before or during the stream: `st.error` with the existing mapping; after partial text, append the "Se ha descartado la estimación parcial." note; store only the error

## 4. Tests

- [ ] 4.1 `tests/helpers.py`: `FakeAnthropicStream`, `openai_chunks()`, `FakeOpenAIStream` (each with optional `error_after` and a `closed` flag); `FakeLLMClient.stream()` and `create(stream=True)` support
- [ ] 4.2 `tests/test_llm_service.py`: deltas in order and result for both providers (OpenAI usage normalised); same request kwargs as non-streaming for both providers (with and without examples, Haiku 5.5 and GPT-6 Luna options); thinking and refusal text never yielded; eager errors without any call; truncated / refused / empty at the end; API error when opening and after two deltas; missing OpenAI usage; `close()` after the first delta closes the SDK stream, logs `estimation_cancelled`, `result` stays `None`; `close()` on a finished stream is a no-op; timing fields
- [ ] 4.3 `tests/test_logging.py`: `estimation_generated` carries `streamed` and `first_token_ms` in both modes; `estimation_cancelled` fields: Anthropic known input usage and `cost_usd_known` equal to the input-side cost, `output_tokens` null; OpenAI all token fields and `cost_usd_known` null; no key or transcription in streamed-call logs
- [ ] 4.4 `tests/test_streamlit_app.py`: fakes switched to streams; the multi-delta answer is shown complete and stored; second transcription independent; error before the stream and error after partial text (discard note, only the error after a rerun); incomplete answer; an interrupted run closes the stream (fake stream `closed` flag, `estimation_cancelled` logged); existing validation and secrecy tests still pass
- [ ] 4.5 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`: all pass

## 5. Verification

- [ ] 5.1 Live, local (about $0.01 each): one streamed estimation per provider whose key is available (Anthropic; OpenAI if `OPENAI_API_KEY` is set) through `stream_estimation()`: deltas arrive, `result` matches the text, `estimation_generated` shows `streamed=true` and `first_token_ms`
- [ ] 5.2 You check in the browser: `uv run streamlit run streamlit_app.py`, paste a transcription and see the estimation being written; send a second one; the API (`POST /api/v1/estimate`) still answers as before

## 6. Documentation

- [ ] 6.1 README (Spanish): Servicio LLM (`stream_estimation()`, same request, timing fields), Interfaz de chat (streaming, partial text discarded on error), Logs (`streamed`, `first_token_ms`, `estimation_cancelled` with its known data and `cost_usd_known` as a lower bound), Estado (nivel 2 hecho)
- [ ] 6.2 CLAUDE.md: request flow and `llm_service` line mention streaming; session 3 step 2 done
