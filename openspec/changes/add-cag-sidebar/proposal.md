# Proposal

## Why

Level 3 of the session 3 exercise (optional; we are doing it) asks for a sidebar that shows what the model is working with: the active system prompt, the static context injected by CAG (the example estimations), and basic metrics of the last call (model, input tokens, output tokens, response time). Today the chat shows only the conversation, so the user can't see what prompt produced an estimation or what it cost.

## What Changes

- **A sidebar (`st.sidebar`) in `streamlit_app.py`**, with four sections in this order:
  1. **Última estimación**: metrics of the latest call that produced an estimation:
     - provider and model;
     - input tokens, as the total sent with its uncached, cache-read and cache-write parts;
     - output tokens;
     - response time (`llm_duration_ms`) and time to first token (`first_token_ms`);
     - cost in USD;
     - evaluation score with the failed checks.

     Before the first estimation it says that no call has been made yet. If the latest turn failed or was interrupted, a note says so and the metrics stay those of the last estimation. The section is filled at the end of each run, so it updates as soon as the stream finishes.
  2. **Modelo configurado**: provider and model from the settings, or the configuration problem if the settings are invalid (field names only, as in the chat).
  3. **System prompt**: the exact prompt the service sends, `build_system_prompt()`, read-only, with its size in characters.
  4. **Contexto CAG**: every `ESTIMATION_EXAMPLES` entry, the client's request (`meeting_summary`) and the example estimation, one expander per example.
- **Metrics stored with each turn.** The reply of a successful turn keeps a small, serialisable summary of its `EstimationResult`, so the sidebar can show the last one and change 4's reports can reuse it. No transcription or key is stored in it.
- **No service change.** Everything comes from the existing `EstimationResult`, `build_system_prompt()`, `ESTIMATION_EXAMPLES` and `get_settings()`.
- **Tests**: `AppTest` checks of each section, the metrics after one and after two estimations, the "no call yet" and "last call failed" states, an invalid configuration, and that nothing secret appears in the sidebar.
- **Docs**: README (Interfaz de chat, Estado) and CLAUDE.md.

Out of scope: request options in the UI and HTML reports (change `add-estimation-report`); cost of failed or truncated calls in the sidebar (the service logs it, but the exception carries no usage).

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `streamlit-chat`: new requirements "CAG context sidebar" (configured model, system prompt, examples) and "Last estimation metrics" (metrics stored per turn and shown in the sidebar, including the empty and failed states).

## Impact

- Changed: `streamlit_app.py`, `tests/test_streamlit_app.py`, README.md, CLAUDE.md.
- No API, service, dependency, CI or Docker change.
- Cost: none. The sidebar makes no LLM call.
