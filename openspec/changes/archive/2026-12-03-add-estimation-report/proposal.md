# Proposal

## Why

The chat always estimates with the configured provider and model, the CAG examples on and the evaluation on, and an estimation disappears when the browser session ends. Comparing the same transcription with different options (another provider or model, without examples, without evaluation) means changing `.env`, restarting, and copying results by hand. Even the API can only switch models within the provider set in `.env`. This change, the session 3 extra, lets each request choose the provider, in the API and in the chat, lets the user pick every request option in the sidebar, and lets them download the results as self-contained HTML reports to keep and compare.

## What Changes

- **Provider per request (service and API).**
  - `generate_estimation()` and `stream_estimation()` accept `provider` (`anthropic` or `openai`; default `LLM_PROVIDER`), and `POST /api/v1/estimate` accepts it as an optional `provider` field.
  - Without `model`, the provider's default model is used: `LLM_MODEL` for the configured provider, the catalog default for the other one.
  - `model` must belong to the selected provider.
  - A provider whose API key is not configured is rejected before any call, with a new `ProviderNotConfiguredError`, which the endpoint maps to 422. Its message names the missing variable, never a value.
  - The settings still require only the key of `LLM_PROVIDER`; the other key stays optional.
- **Request options in the sidebar** (`streamlit_app.py`), in a new "Opciones" section that replaces "Modelo configurado". The same four options the API accepts:
  - `provider`: a selector with the providers whose API key is configured, defaulting to `LLM_PROVIDER`; the providers without a key are listed with the variable to set;
  - `model`: a selector with the catalog models of the selected provider, defaulting to that provider's default model, and reset to it when the provider changes;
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
  - a summary table, one row per estimation, with provider, model, options, tokens, cost, time and score;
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
- **Tests**:
  - `tests/test_report.py`: content, escaping, CSP, file names, comparison table;
  - new `AppTest` cases: options passed to the service, provider and model selectors, prompt variant, download buttons and file names, clear history;
  - provider override in the service and in the endpoint;
  - dependency checks.
- **Docs**: README (Opciones de la petición: `provider`; Interfaz de chat: Opciones, Informes; Estado: extra hecho) and CLAUDE.md.

Out of scope:

- server-side storage of reports or history;
- a PDF export (the browser can print the HTML);
- the future request options (`num_examples`, `max_tokens`, …);
- reports of failed calls.

## Capabilities

### New Capabilities

- `estimation-report`: the HTML reports: per-estimation and session comparison content, file names, escaping and self-containment rules.

### Modified Capabilities

- `request-options`: "Optional request parameters" gains `provider`; "Model override" checks the model against the selected provider; new "Provider override".
- `llm-estimation-service`: "Provider and model selection" covers the per-request provider and the unconfigured-provider error.
- `estimate-endpoint`: "Request schema" accepts `provider`; "Error mapping" maps `ProviderNotConfiguredError` to 422.
- `streamlit-chat`:
  - modified "One transcription, one estimation" (each message is sent with the selected options);
  - modified "CAG context sidebar" (the options section replaces "Configured model"; the prompt follows `use_examples`);
  - modified "Last estimation metrics" (the summary gains `evaluate` and `created_at`; the section shows the options);
  - new "Estimation options";
  - new "Report downloads";
  - new "Clear history".
- `project-structure`: "Declared dependencies" adds `markdown` to the `ui` group.

## Impact

- Changed:
  - `app/services/llm_service.py`, `app/schemas/estimation.py`, `app/routers/estimations.py` (provider per request);
  - `streamlit_app.py`;
  - tests: `tests/test_streamlit_app.py`, `tests/test_structure.py`, `tests/test_llm_service.py`, `tests/test_estimations.py`;
  - `pyproject.toml`, `uv.lock`, `requirements.txt`;
  - README.md, CLAUDE.md.
- New: `app/report.py`, `tests/test_report.py`.
- API: one new optional request field and one new 422 case. Requests without `provider` behave as before. No settings, CI or Docker change. `app/report.py` is copied into the image but never imported by the API, so `markdown` is not needed there.
- Cost: none. Reports and options make no extra LLM call.
