# Design

## Context

`streamlit_app.py` is an HTTP client of the API (`api_client.py`). Each run draws the sidebar (metrics, "Opciones" with the three prompt parameters and the technical options, session box, system prompt and examples from `GET /api/v1/context`) and the conversation: every turn (`{"transcription", "reply"}` in `st.session_state.turns`) as a user message and an assistant reply, then `st.chat_input`. A new message is streamed from `POST /api/v1/estimate/stream` into an assistant message with `st.write_stream`; the stream is closed in a `finally`, so an interrupted run cancels the estimation in the API. Replies carry metrics (reports, sidebar) built from the `done` event.

The session 4 brief asks for `st.form` with the description and the three selectors, posting an `EstimationRequest`. Decisions taken with the user: form on top and results below, newest first; the technical options stay in the sidebar; a "Ver prompt" button in the form refreshes the sidebar prompt.

## Goals / Non-Goals

**Goals:**

- The input is an `st.form` with exactly the brief's fields plus a preview button.
- Everything the chat does today keeps working: streaming, interruption and cancellation, metrics, reports, cache and fallback notes, errors without secrets, 422 warnings, API-down behaviour, clear history.
- The sidebar prompt stays truthful: it is the prompt of the parameters it says.

**Non-Goals:**

- No API, client or report change.
- No local validation (the API's 422 stays the only validation).
- No switch to `POST /api/v1/estimate` (the brief's route): streaming through `/estimate/stream` sends the same body and keeps the live text and cancellation.
- No live prompt preview on every selector change (not possible inside a form).

## Decisions

### The form

```python
with st.form("estimation_form", clear_on_submit=False):
    st.text_area("Descripción del proyecto", key="form_description", height=200, placeholder=...)
    # three selectboxes, keys form_project_type / form_detail_level / form_output_format,
    # values and defaults from /config, Spanish names via app.report.parameter_label()
    estimate = st.form_submit_button("Estimar", type="primary")
    preview = st.form_submit_button("Ver prompt")
```

- `clear_on_submit=False`: the description stays, so the same text can be estimated with other parameters (the comparison report labels it with the same `T1`).
- The selectors' values live in `st.session_state` under their keys. Streamlit commits a form's values when either submit button is pressed, before the rerun runs, so the code above the form (the sidebar) already sees the submitted values.
- When `/config` cannot be loaded, the form shows the text area and the buttons without the selectors, and a request sends the suggested defaults (`DEFAULT_OPTIONS`), as today.
- An empty description is sent like any other: the API answers 422 and the reply is the length warning. The chat keeps no local check.

Alternative: selectors outside the form, live (rejected by the user: the form would only hold the text). Alternative: `clear_on_submit=True` (rejected: re-estimating with other parameters is the main use of the form).

### "Ver prompt"

The second submit button commits the form without estimating. The sidebar asks `GET /api/v1/context` for the parameters in `st.session_state` (the last submission, or the defaults before any), so after "Ver prompt" it shows the prompt of the current selection. A caption under the prompt names the parameters it was built for ("Para: Tienda online · Resumen · Narrativo"), so a stale view is never mistaken for the current selection. The examples toggle is a sidebar widget, outside the form, so the prompt keeps following it live.

### Results newest first

The page shows the form, then a container for the new result, then the earlier turns from newest to oldest. The new turn is streamed into the container placed right below the form, after the earlier turns are drawn (Streamlit containers can be filled out of order), so the history is visible while the new estimation streams. Each turn is drawn as today: the submitted text in a user message (with a caption of its parameters) and the reply in an assistant message, with the footer (metrics, cache and fallback notes, report download).

A turn stores the parameters it was sent with (`turn["parameters"]`), so failed or interrupted turns also show them. The interruption note logic (a turn with no reply yet is drawn as interrupted) is unchanged.

### Sidebar options

"Opciones" loses the three parameter selectors (now in the form) and keeps provider, model, the three toggles, their captions and the fallback order. `render_options()` returns the technical options; the request merges them with the form's parameters.

### Texts

The page description says to paste the transcription in the form, pick the parameters and press "Estimar"; each estimation is independent. The placeholder moves from the chat input to the text area. The interruption note talks about a new estimation instead of a new message.

## Risks / Trade-offs

- [The sidebar prompt can lag behind unsubmitted form changes] → by design of `st.form`; the caption names the parameters of the prompt shown, and "Ver prompt" refreshes it.
- [Pressing "Estimar" while a result streams interrupts it] → same as sending a new chat message today: the turn is marked as interrupted and the API cancels the call.
- [AppTest form support] → AppTest exposes form widgets and `form_submit_button`s as buttons with keys; the tests drive the form through them.
- [Brief says `POST /estimate`] → documented departure, kept from session 3: the stream route takes the same body and adds live text and cancellation.

## Migration Plan

UI only; no data. Rollback is reverting the commit.

## Open Questions

None.
