# Design

## Context

`app/services/llm_service.py` has one non-streaming function per provider, `_generate_with_anthropic` and `_generate_with_openai`. Each one:

1. builds the request inline: system prompt with cache control, messages, token limit, cache key, per-model options;
2. makes the call and maps SDK errors through `_upstream_error()` / `_log_request_failed()`;
3. builds a `CallInfo`;
4. works out `incomplete` from the stop reason;
5. normalises the usage and hands everything to `_build_result()`, which computes the cost, logs `estimation_generated` / `estimation_incomplete`, evaluates the text and returns an `EstimationResult`.

`PROVIDERS` maps the provider name to the generate function. `generate_estimation()` validates the input, resolves the provider and the model override, and dispatches.

`streamlit_app.py` (change 1) calls `generate_estimation()` behind `st.spinner` and renders the reply with `st.markdown`. Level 2 of the brief asks for token-by-token output (`st.write_stream` or placeholder + delta).

SDK facts (anthropic 2.12, openai 3.57, checked in the installed packages):

- Anthropic: `client.messages.stream(**kwargs)` is a context manager returning a `MessageStream`. It has `text_stream` (text deltas only, no thinking), `get_final_message()` (the full `Message`, with `usage`, `stop_reason`, `stop_details`, `model`), `request_id`, and `close()`.
- OpenAI: `client.chat.completions.create(**kwargs, stream=True, stream_options={"include_usage": True})` returns an iterable `Stream[ChatCompletionChunk]` with `close()`. Each chunk carries `id` and `model`, and each choice has `delta.content`, `delta.refusal` and, on the last choice chunk, `finish_reason`. With `include_usage`, a final chunk with `choices == []` carries `usage`, and it has the same shape as the non-streaming `usage`.

## Goals / Non-Goals

**Goals:**

- A streaming entry point with exactly the non-streaming request and the same result, logs, cost and evaluation.
- Errors and incomplete answers behave as they do today, plus a defined behaviour for a stream that fails partway or is abandoned.
- The chat shows the estimation as it is written.
- The data change 3 needs (duration, time to first token) is part of the result.

**Non-Goals:**

- A streaming HTTP endpoint (SSE). The API keeps one JSON response.
- Async clients. Streamlit runs the script synchronously, so the sync SDK clients are kept.
- Showing the evaluation or the metrics in the UI (change 3).
- Retrying a stream that failed partway. The SDK retries only when it opens the connection, and the user can resend the message.

## Decisions

### 1. Request builders shared by both modes

Each provider gets one function that builds its request kwargs: `_anthropic_request(model, user_message, use_examples)` and `_openai_request(...)`. Both the generate and the stream function call it.

- The streaming request is then the non-streaming one plus only the streaming flag. A test compares the two kwargs dicts, which is the "Same request as non-streaming" scenario.
- Alternative: implementing `generate_estimation()` by draining the stream, so there's only one code path. Rejected: it would change the API's call path and every existing provider test and fake, for a change that is about the UI. It could be revisited later.

### 2. Shared response handling

The stop-reason logic and the usage normalisation move into small helpers per provider: `_anthropic_outcome(message)` returns the `stop_reason`, the `incomplete` tuple and the usage, and `_openai_outcome(finish_reason, refusal, usage)` does the same for OpenAI. Both modes call them, so a truncated or refused answer is detected the same way in each.

- For OpenAI streams, the refusal is assembled from `delta.refusal` pieces. A non-empty refusal makes the answer incomplete, as `message.refusal` does today, and refusal text is never yielded as estimation text.

### 3. `EstimationStream`: an iterable with a `result`

```python
class EstimationStream:
    result: EstimationResult | None   # set when the iteration ends normally
    def __iter__(self) -> Iterator[str]: ...
    def close(self) -> None: ...
```

It wraps a provider generator that yields text deltas and finally returns the `EstimationResult`. The wrapper catches the generator's `StopIteration.value` and stores it in `result`.

- `st.write_stream()` takes any iterable of strings, so the UI passes the stream as it is, then reads `stream.result`.
- Alternative: yield a sentinel `EstimationResult` as the last item. Rejected because every consumer would have to filter it out, and `st.write_stream` would try to render it.
- Alternative: a callback (`on_result`). Rejected because an attribute is easier to test and to read.

`stream_estimation()` does its checks eagerly (`build_user_message`, provider lookup, `_resolve_settings`) and returns the wrapper. No network request happens until the first `next()`, so an invalid call fails right away, while creating the stream costs nothing.

### 4. Provider stream functions

- **Anthropic.** It opens the stream with `with client.messages.stream(**request) as stream:`, yields each non-empty item of `stream.text_stream`, then calls `stream.get_final_message()` and builds the result as `_generate_with_anthropic` does today. `stream.request_id` goes to `CallInfo.provider_request_id`.
- **OpenAI.** It calls `create(**request, stream=True, stream_options={"include_usage": True})` and iterates the chunks:
  - every chunk: record `id` and `model`;
  - every choice: yield non-empty `delta.content`, append `delta.refusal`, record `finish_reason`;
  - final chunk: keep `usage`.

  It closes the stream in `finally`. If no usage chunk arrives, it raises `LLMUpstreamError("The stream ended without usage.", retryable=True)`, because the cost can't be computed and the stream was cut.
- **Timing.** `start = perf_counter()` before opening, `first_token_ms` at the first yielded delta, `llm_duration_ms` after the last event. `CallInfo` gains `streamed` and `first_token_ms`, so `estimation_generated` and `estimation_incomplete` carry them. Non-streamed calls log `streamed=False, first_token_ms=None`.
- **Errors.** `anthropic.APIError` / `openai.APIError` raised while opening or iterating go through the existing `_upstream_error()` + `_log_request_failed()`. Mid-stream error events are `APIError`s in both SDKs, so they are handled the same way. Found during apply: a connection cut partway raises the HTTP client's `httpx2.TransportError`, which neither SDK wraps once the stream is open. It is mapped to a retryable `LLMUpstreamError("The connection to the LLM API was lost.")` with the same `llm_request_failed` event.
- **Cancellation.** A `GeneratorExit` (from `close()` or the generator being collected) is caught in the provider generator. It logs `estimation_cancelled` and is re-raised. The SDK stream is closed by the `with` / `finally`, which stops generation and billing. The event carries everything known at that point and nothing estimated:
  - both providers: `model_snapshot`, `provider_request_id`, `first_token_ms`, `llm_duration_ms` (until closing), `output_chars`. The request ID is the link to the exact billed amount in the provider's console;
  - Anthropic: the input-side usage, which arrives in `message_start` and is read from `stream.current_message_snapshot.usage` (`input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`). `cost_usd_known` is computed from those tokens with the same price table, with `output_tokens=0` in the calculation, and `output_tokens` is logged as null;
  - OpenAI: usage only comes in the final chunk, so every token field and `cost_usd_known` are null.

  Estimating output tokens from `output_chars` (about 4 characters per token) was rejected: a guessed figure in a cost log is easy to mistake for a real one. `cost_usd_known` is named so it reads as a lower bound, not the bill.

`PROVIDERS` becomes `dict[str, Provider]`, where `Provider` is a small frozen dataclass with `generate` and `stream`. Tests that replace `PROVIDERS` entries are updated.

### 5. `EstimationResult` timing fields

`llm_duration_ms: float | None = None` and `first_token_ms: float | None = None`, with defaults so existing constructors keep working. The router and the response schema don't use them yet: the API response is unchanged. Change 3 reads them in the sidebar.

### 6. The chat

```python
with st.chat_message("assistant"):
    stream = stream_estimation(text, settings)
    try:
        st.write_stream(stream)
    except LLMServiceError as e:
        ...  # st.error(...), store only the error
```

- `stream_estimation()` itself can raise `UnsupportedProviderError` / `UnsupportedModelError`, so the call sits inside the same `try`.
- `st.write_stream` creates its own element and renders the text as Markdown as it arrives. On success, `stream.result.estimation` (stripped, the same text) is stored with `kind="estimation"`.
- If an error comes after some text, `st.write_stream` has already drawn the partial text. The app then adds `st.error` below it, with " Se ha descartado la estimación parcial." added to the message, and stores only the error. On the next rerun the partial text is gone. Keeping partial estimations would show unchecked, possibly cut tables as if they were results.
- **Interrupted turns** (found during apply and in the browser check). With the default `runner.fastReruns`, a new message doesn't rerun the current script. Streamlit asks the old run to stop and **starts the new run at once, in another thread**. The old run only stops at its next Streamlit call (its next delta), so anything it writes in its `finally` reaches `st.session_state` after the new run has drawn the history: late, and out of order. A first version that appended the note from the old run's `finally` showed nothing in the browser.

  So the history is a list of turns `{transcription, reply}`. A turn's `reply` is `None` until the run that answers it records it, whenever that run ends: the estimation, the error, or the note if it was interrupted. When a run draws the history, a past turn with `reply is None` can only belong to a run that was stopped, so it is drawn with the "Estimación interrumpida…" note right away. The old run's late write fills in the same turn, so later reruns show the same thing.
- The stream is closed in a `finally` around the rendering. When the user sends a new message during a stream, Streamlit interrupts the script run by raising its stop/rerun exception from inside `st.write_stream`. Without the `finally`, the generator would only be closed when garbage-collected. With it, the provider stream is closed and `estimation_cancelled` is logged before the new run starts. `EstimationStream.close()` does nothing on a finished stream, so the `finally` is safe after a normal end.
- The `st.spinner` is removed: the streamed text is the progress indicator. Until the first token arrives (about 1 s with a cached prompt), `st.write_stream` shows nothing; that's acceptable.

### 7. Fakes for tests

`tests/helpers.py` gets:

- `FakeAnthropicStream(deltas, final_message, error_after=None)`: a context manager with `text_stream`, `get_final_message()`, `request_id` and `close()`, which records whether it was closed;
- `openai_chunks(deltas, finish_reason, usage, refusal=None)`: the chunk sequence;
- `FakeOpenAIStream(chunks, error_after=None)`: an iterator with `close()`.

`FakeLLMClient` gets a `stream(**kwargs)` method (Anthropic) and records calls the same way, and its `create()` returns the fake stream when called with `stream=True` and the client was given one.

`AppTest` runs `st.write_stream` to the end and exposes the written text as a markdown element, so UI tests assert on the final text and on the stored history.

## Risks / Trade-offs

- [The two modes drift apart] → Shared request builders and outcome helpers, plus a test that the two requests are equal for both providers.
- [Partial text discarded] → Deliberate (decision 6); the message says so, and the user can resend.
- [Cancellation isn't observed in every case: a closed browser tab may let the script run finish] → The stream then simply completes and is logged as `estimation_generated`. A new message always interrupts the run, and the UI's `finally` closes the stream at once.
- [A cancelled call's cost is only partly known] → `cost_usd_known` is a lower bound (input side, Anthropic only), and `provider_request_id` leads to the exact amount in the provider's console.
- [OpenAI stream ends without the usage chunk (proxy or network cut)] → `LLMUpstreamError` with `retryable=True`; nothing is estimated without usage.
- [`AppTest` doesn't show intermediate renders] → The order and content of deltas are checked in service tests. The UI tests check the final rendering and the history, and the live check in the browser confirms the visible streaming.

## Migration Plan

Additive for the API. The UI switches to streaming in the same change. Rollback means reverting the change: `generate_estimation()` and the endpoint are untouched apart from the shared helpers.

## Open Questions

None.
