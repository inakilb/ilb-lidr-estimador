# Design

## Context

After changes 1 and 2, `streamlit_app.py`:

- keeps the conversation in `st.session_state.turns` as `{transcription, reply}`;
- streams each estimation with `stream_estimation()` and `st.write_stream`;
- stores the reply when the stream ends. `reply` is `{"role", "kind", "content"}`, or `None` while it is being answered.

The `EstimationStream` that produced the reply holds an `EstimationResult` with everything level 3 asks for: model, provider, the four token counts, cost, `llm_duration_ms`, `first_token_ms`, `use_examples` and the evaluation. Today the app reads only its `estimation` text.

The static context lives in `app/context/examples.py` (`ESTIMATION_EXAMPLES`, 7 entries in English, each with `meeting_summary` and `estimation`). The prompt comes from `build_system_prompt()`: about 22,900 characters with the examples, cached with `lru_cache`.

Streamlit draws elements in the order the script calls them, also inside the sidebar. A container created early can be filled later in the same run.

## Goals / Non-Goals

**Goals:**

- Show the brief's three items: the active system prompt, the injected examples, and the last call's model, input and output tokens and response time. Add cost, time to first token and score, which are already available.
- The metrics update in the same run that streams the estimation, without a second run.
- Keep a per-turn record of the metrics that change 4 can put into its HTML reports.

**Non-Goals:**

- Choosing options in the sidebar (`model`, `use_examples`, `evaluate`): change 4. This change always shows the prompt with examples, which is the only variant the chat sends today.
- Cost of calls that ended in an error. `IncompleteEstimationError` and `LLMUpstreamError` carry no usage, and changing that is a service change for little benefit. The logs already record that cost.
- Charts or history of metrics across turns.

## Decisions

### 1. Metrics summary stored on the reply

When a stream ends, the app builds `metrics = estimation_metrics(result)`, a plain dict with the fields listed in the spec, and stores it on the reply: `{"role": "assistant", "kind": "estimation", "content": ..., "metrics": {...}}`. Error, invalid and interrupted replies have no `metrics`.

- **Why a dict, not the `EstimationResult` itself.** It holds only what the UI shows and the reports need. It doesn't keep a second copy of the estimation text (already in `content`), and it is JSON-serialisable for change 4. The `EstimationEvaluation` is reduced to `score` and the names of the failed checks.
- **Why on the reply, not a separate `last_metrics` key.** "Latest estimation" is then derived from the turns, so there is no second piece of state that a concurrent run (the fast-reruns case from change 2) could leave stale. The sidebar walks the turns backwards and takes the first reply that has `metrics`.

### 2. Metrics section filled at the end of the run

`main()` draws the sidebar skeleton first, creating `metrics_box = st.sidebar.container()` before the other sections, and calls `render_metrics(metrics_box, st.session_state.turns)` as its last step, after the stream.

- During the stream, the box still shows the previous metrics; it is only redrawn at the end. The new estimation's metrics then appear without a rerun.
- `render_metrics` also has to run when the chat flow returns early (no input, invalid input). So `main()` is split into `_chat()` (the existing flow, whose early exits are plain `return`s) and a wrapper that calls `_chat()` and then `render_metrics()`.
- This is a plain sequential call, not a `finally`. When Streamlit stops the run (a `StopException` / `RerunException`, which are `BaseException`s), `render_metrics` is skipped. Drawing then would be wasted, because the new run redraws everything, and it could raise again.

### 3. What the metrics section shows

- `st.metric` tiles in two columns: input tokens, output tokens, response time, cost.
- A caption with the provider and model.
- A caption with the input breakdown ("111 sin caché · 6.736 de caché · 0 escritos en caché") and the time to first token.
- The score as "Evaluación: 0,91", followed by the failed checks when there are any.
- "Total sent" for input tokens is uncached + cache read + cache write, which is what the model actually read. The breakdown makes the effect of prompt caching visible: the first call writes about 6,700 tokens to the cache, and the following ones read them at 10 % of the price.
- Formatting: one helper, `_es_number(value, decimals=0)`, formats `6847` → `6.847` and `0.012906` → `0,0129` (4 decimals for USD, 1 for seconds). Seconds are `ms / 1000`.
- States:
  - no estimation yet: `st.info("Todavía no hay ninguna estimación.")`;
  - the latest turn has no metrics but an earlier one does: `st.caption("La última llamada no produjo una estimación; se muestran las métricas de la anterior.")` above the tiles.

### 4. The static sections

- **Configured model.** `get_settings()` in a `try`. On success, a caption with the provider and model; on a `ValidationError`, `st.warning(describe_config_error(e))`. This reuses `_load_settings()` from change 1 (which also sets up logging), so a broken `.env` is visible before sending anything.
- **System prompt.** `st.expander("System prompt (N caracteres)")` holding `st.code(build_system_prompt(), language=None, wrap_lines=True, height=400)`. `st.code` is read-only, keeps the exact text (no Markdown rendering of the XML tags), and has a copy button. The prompt is about 23k characters, so the fixed height keeps the sidebar usable.
- **CAG context.** `st.subheader(f"Contexto CAG ({len(ESTIMATION_EXAMPLES)} ejemplos)")`, then one `st.expander(f"{i}. {title}")` per example. The title is the first sentence of the `meeting_summary`, cut at 60 characters. Inside: the `meeting_summary` as a caption and the `estimation` as Markdown. Expanders can't be nested in Streamlit, so the section uses a subheader, not an outer expander.
- Section order in the sidebar: metrics, configured model, prompt, examples. Metrics come first because they change with each estimation, while the rest is static.

### 5. Tests with `AppTest`

`at.sidebar` exposes `metric`, `code`, `expander`, `caption`, `markdown`, `warning` and `info`. The tests:

- run the app with the fake streams, and assert the metric values (Spanish format), the code block text equal to `build_system_prompt()`, and the number of example expanders and their contents;
- simulate the failed-latest-turn state by queueing a stream for the first transcription and an API error for the second;
- inspect `at.session_state["turns"]` to check the metrics summary has the expected keys, and contains neither the transcription nor the estimation text.

## Risks / Trade-offs

- [Drawing about 23k characters of prompt and 7 estimations on every rerun] → They are cheap text elements, and the expanders stay collapsed. Streamlit sends only the changes. If it ever feels slow, the sections can move into an `st.fragment`.
- [Metrics of the previous estimation shown while a new one streams] → Expected: the box is redrawn at the end of the run. The streamed text is the progress indicator.
- [The "latest" logic depends on reply order under concurrent runs] → It reads the turns list, which is the single source of truth. A late write from a stopped run only fills its own turn.

## Migration Plan

UI only, additive. Rollback means reverting `streamlit_app.py` and its tests. Turns stored before this change have no `metrics` and count as "no estimation", which only matters within a running session.

## Open Questions

None.
