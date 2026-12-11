# Tasks

## 1. Form

- [ ] 1.1 `streamlit_app.py`: replace `st.chat_input` with an `st.form` (`clear_on_submit=False`) at the top of the page: text area "Descripción del proyecto", the three parameter selectors (keys `form_project_type`, `form_detail_level`, `form_output_format`; values and defaults from `/config`; Spanish names from `app.report.parameter_label()`), and the "Estimar" (primary) and "Ver prompt" submit buttons; without `/config`, no selectors and the default parameters
- [ ] 1.2 "Estimar" adds a turn with the description and the submitted parameters and streams its reply as today (`stream_reply()`), merging the form's parameters with the sidebar's technical options; "Ver prompt" adds nothing and sends nothing
- [ ] 1.3 Update the page texts: description (paste, choose, press "Estimar"; each estimation independent), text area placeholder, interruption note

## 2. Results and sidebar

- [ ] 2.1 Draw the turns below the form, newest first, with a container right below the form for the new turn, filled after the earlier turns are drawn; each user message shows the turn's parameters (Spanish names) in a caption; store `turn["parameters"]`
- [ ] 2.2 "Opciones" keeps provider, model and the three toggles; the three parameter selectors leave the sidebar
- [ ] 2.3 The sidebar asks `/context` for the form's parameters from `st.session_state` (defaults before any submission) and shows a caption naming them under the system prompt

## 3. Tests

- [ ] 3.1 Update `tests/test_streamlit_app.py` helpers to drive the form (text area, selectors and the "Estimar" button) instead of `st.chat_input`, and adapt the tests that read the conversation order (newest first)
- [ ] 3.2 New tests: form on first load (fields, defaults, buttons, no chat input); estimate with chosen parameters (request body, text kept); "Ver prompt" refreshes the sidebar prompt and its caption without a request or a turn; form without `/config` (no selectors, defaults sent); results newest first with their parameters; sidebar has no parameter selectors
- [ ] 3.3 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`

## 4. Docs

- [ ] 4.1 README.md (Spanish): the chat section becomes the form (fields, buttons, "Ver prompt", results newest first, sidebar contents)
- [ ] 4.2 CLAUDE.md: `streamlit_app.py` description, session 4 list

## 5. Manual check

- [ ] 5.1 With the API and the app running: estimate a sample transcription, change the parameters and press "Ver prompt" (the sidebar prompt changes, no new result), estimate again (the new result appears first), and check the report download and "Limpiar historial"
