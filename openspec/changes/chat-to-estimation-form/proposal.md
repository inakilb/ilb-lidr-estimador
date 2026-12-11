# Proposal

## Why

Session 4's brief (part 1, class content 1) replaces the chat with a form: the user no longer writes free text into a chat box, they fill in typed fields (the project description and the three prompt parameters) and press a button, and the client sends an `EstimationRequest`. `add-typed-estimation-request` already gave the API that contract and the chat three sidebar selectors as a bridge; the input is still `st.chat_input`. This change finishes part 1 of the brief: the input becomes an `st.form`.

## What Changes

- The chat input (`st.chat_input`) is replaced by an `st.form` at the top of the page with:
  - a text area "Descripción del proyecto" (the meeting transcription or a summary);
  - the three prompt parameters ("Tipo de proyecto", "Nivel de detalle", "Formato de salida"), moved from the sidebar into the form, with Spanish names and the defaults from `GET /api/v1/config`;
  - two submit buttons: **"Estimar"** (sends the estimation) and **"Ver prompt"** (sends nothing; refreshes the sidebar's system prompt for the parameters currently in the form).
- The text stays in the form after submitting, so the same description can be estimated again with other parameters.
- The results are shown below the form, **newest first**: each one as the submitted description (with its parameters) and its reply, streamed as today, with the metrics footer and the report download.
- The sidebar keeps the technical options (provider, model, use examples, evaluate, use cache), the metrics, the session box, the system prompt and the examples. The system prompt follows the parameters of the last submission of the form (either button) and the examples toggle; before any submission, the defaults.
- Inside a form, changing a selector does not rerun the app (Streamlit's form semantics), which is why "Ver prompt" exists.
- Validation stays in the API (422 shown as a warning), streaming stays (`POST /api/v1/estimate/stream`), and the reports are unchanged.
- README (Spanish) and CLAUDE.md describe the form.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `streamlit-chat`: the input is an `st.form` (new requirement "Estimation form"); the entry point, one-request-per-submission, session history (newest first), validation warning, API-unavailable behaviour, CAG context sidebar (prompt of the last form submission, "Ver prompt") and options (parameters leave the sidebar) change accordingly.

## Impact

- Code: `streamlit_app.py` (form, history order, sidebar options without the parameters, prompt source). No API, client, report or service change.
- Tests: `tests/test_streamlit_app.py` drives the form (text area, selectors and submit buttons) instead of `st.chat_input`.
- Docs: README.md (chat section), CLAUDE.md.
