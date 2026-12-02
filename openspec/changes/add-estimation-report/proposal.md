# Proposal

## Why

The chat always estimates with the configured model, the CAG examples on and the evaluation on, and an estimation disappears when the browser session ends. Comparing the same transcription with different options (another model of the provider, without examples, without evaluation) means changing `.env`, restarting, and copying results by hand. This change, the session 3 extra, lets the user pick the request options in the sidebar and download the results as self-contained HTML reports to keep and compare.

## What Changes

- **Request options in the sidebar** (`streamlit_app.py`), in a new "Opciones" section that replaces "Modelo configurado". The same three options the API accepts:
  - `model`: a selector with the catalog models of the configured provider, defaulting to `LLM_MODEL`;
  - `use_examples`: a toggle, on by default;
  - `evaluate`: a toggle, on by default.

  Each new message is estimated with the options selected when it is sent. The "System prompt" section shows the variant that will be sent: without the examples when `use_examples` is off. When `use_examples` is off, the "Contexto CAG" section says the examples are not being sent.
- **Options recorded per turn.** The metrics summary stored with each estimation gains `evaluate` and `created_at` (local time of the request), so every reply records how it was produced. The metrics section shows them.
- **Per-estimation HTML report.** Each estimation gets a "Descargar informe" button (`st.download_button`, no rerun on click). The file is named with the timestamp, model and options, e.g. `estimacion-20261201-153012-claude-haiku-4-5-con-ejemplos-evaluada.html`. It contains:
  - date, provider, model and options;
  - the metrics: tokens with their parts, cost, response time, time to first token, score and failed checks;
  - the estimation rendered from Markdown;
  - the transcription, collapsed (`<details>`).
- **Session comparison HTML report.** A sidebar section "Sesión" with a download button for one report of every estimation in the session:
  - a summary table, one row per estimation, with model, options, tokens, cost, time and score;
  - a column that labels each distinct transcription (T1, T2…), so estimations of the same input are easy to spot;
  - then each estimation as in the single report.

  Turns without an estimation (error, invalid, interrupted) are left out, with a count.
- **"Limpiar historial" button** in the same section: empties the conversation (and with it the metrics and the comparison).
- **Reports are safe to open:**
  - generated in memory and only downloaded by the browser; nothing is stored on the server;
  - self-contained: inline CSS, no remote resources, and a Content-Security-Policy that blocks scripts and remote loads;
  - escaped: the transcription is plain escaped text; raw HTML in the estimation is shown as text, not rendered; links are kept only for `http`, `https` and `mailto`; images become their alt text;
  - no key and no system prompt in the report.
- **New dependency** `markdown` (Python-Markdown) in the `ui` group, to render the estimation in the report; `requirements.txt` re-exported. The API image stays without it.
- **New module** `app/report.py`: pure functions that build the file names and the HTML, used only by the chat.
- **Tests**: `tests/test_report.py` (content, escaping, CSP, file names, comparison table), new `AppTest` cases (options passed to the service, prompt variant, download buttons and file names, clear history), dependency checks.
- **Docs**: README (Interfaz de chat: Opciones, Informes; Estado: extra hecho) and CLAUDE.md.

Out of scope:

- server-side storage of reports or history;
- a PDF export (the browser can print the HTML);
- the future request options (`num_examples`, `max_tokens`, …);
- reports of failed calls.

## Capabilities

### New Capabilities

- `estimation-report`: the HTML reports: per-estimation and session comparison content, file names, escaping and self-containment rules.

### Modified Capabilities

- `streamlit-chat`:
  - modified "One transcription, one estimation" (each message is sent with the selected options);
  - modified "CAG context sidebar" (the options section replaces "Configured model"; the prompt follows `use_examples`);
  - modified "Last estimation metrics" (the summary gains `evaluate` and `created_at`; the section shows the options);
  - new "Estimation options";
  - new "Report downloads";
  - new "Clear history".
- `project-structure`: "Declared dependencies" adds `markdown` to the `ui` group.

## Impact

- Changed: `streamlit_app.py`, `tests/test_streamlit_app.py`, `tests/test_structure.py`, `pyproject.toml`, `uv.lock`, `requirements.txt`, README.md, CLAUDE.md.
- New: `app/report.py`, `tests/test_report.py`.
- No API, service, CI or Docker change. `app/report.py` is copied into the image but never imported by the API, so `markdown` is not needed there.
- Cost: none. Reports and options make no extra LLM call.
