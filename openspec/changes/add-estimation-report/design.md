# Design

## Context

After changes 1 to 3, `streamlit_app.py`:

- keeps the conversation in `st.session_state.turns`, as `{transcription, reply}`;
- streams each estimation with `stream_estimation(text, settings)` and the default options;
- stores `reply["metrics"]` (`estimation_metrics(result)`) on successful estimations;
- draws a sidebar with these sections: metrics (filled at the end of the run), configured model, system prompt, CAG examples.

The service already accepts three options (`model`, `use_examples`, `evaluate`). An unsupported `model` raises `UnsupportedModelError`, which the chat already maps to "Configuración no soportada". `build_system_prompt(use_examples)` returns either variant.

The provider, however, is fixed per process: `_resolve_settings()` only lets `model` change within `LLM_PROVIDER`. The settings validator requires the configured provider's key; the other key is optional and may already be in `.env` (the user's has both). `PROVIDERS` maps `anthropic` and `openai` to their implementations, and each one reads its key from the settings it receives.

Streamlit facts that shape the design (1.67):

- changing a widget reruns the script;
- with fast reruns, that rerun stops a stream in progress, exactly like a new message;
- `st.download_button(..., on_click="ignore")` downloads without a rerun;
- the button needs its data when it is drawn, so the HTML is built on every run for every button shown;
- `AppTest` exposes `selectbox`, `toggle`, `button` and `download_button`.

## Goals / Non-Goals

**Goals:**

- Compare estimations of the same transcription with different options, inside one session, and keep the result as files.
- Reports that are safe to open whatever the model or the user pasted, and that work offline.
- Keep the chat's existing behaviour with the default options identical.

**Non-Goals:**

- Persisting history or reports on the server, or reloading a report into the chat.
- Re-running a past transcription with new options in one click (the user pastes it again; possible future extra).
- PDF export (the browser prints the HTML).
- Reports for failed calls (no usage reaches the UI, see change 3).

## Decisions

### 0. Provider per request, in the service

`_prepare(transcription, settings, provider, model)` resolves the request's settings in one place, for both entry points. It returns `settings.model_copy(update={"llm_provider": ..., "llm_model": ...})`, so the provider implementations stay unchanged: they already read the provider's key and the model from the settings they get.

- **Resolution order:**
  1. `provider or settings.llm_provider`;
  2. unregistered → `UnsupportedProviderError` (as today);
  3. key missing → `ProviderNotConfiguredError`;
  4. `model or default`, where the default is `settings.llm_model` for the configured provider and `DEFAULT_MODELS[provider]` for the other;
  5. a `model` given explicitly must be a catalog model of that provider → otherwise `UnsupportedModelError`, with the allowed list of that provider.
- **Why `model_copy`, not new arguments to each provider function.** Every provider already takes `settings`. A copy with the effective provider and model keeps one source of truth for "which key, which model". The settings validator is not re-run, and does not need to be: the rules it enforces (key present, model of the right provider) are checked here explicitly.
- **`ProviderNotConfiguredError(LLMServiceError)`, mapped to 422.**
  - Not `UnsupportedProviderError` (501): that means "not implemented", while here the provider exists and only this server lacks its key.
  - Not a 500: the server's configuration is valid for its default provider, and the client chose an option that this server does not offer.
  - The message: `Provider 'openai' is not available: OPENAI_API_KEY is not set; available providers: anthropic.` No value is ever included.
- **`available_providers(settings) -> list[str]`**: the registered providers with a key, the configured one first. The chat uses it for the selector.
- **API field `provider: LLMProvider | None`.** It reuses the settings' `Literal["openai", "anthropic"]`, so an unknown name is a schema 422 that lists the allowed values. The router passes it through like the other options. The `model` field's description changes from "of the configured provider" to "of the request's provider".
- **Logs.** `llm_request_started` and `estimation_generated` already carry `provider` and `model` from the effective settings, so a per-request provider shows up in them with no change.
- **Prompt caching.** Each provider has its own cache, so switching providers within a session writes the prompt once per provider. This is expected, and the metrics show it.

### 1. Options as keyed widgets, read when a message is sent

The "Opciones" section draws four keyed widgets:

- `st.selectbox("Proveedor", key="opt_provider")`, with `available_providers(settings)`;
- `st.selectbox("Modelo", key="opt_model")`, with the models of the selected provider;
- `st.toggle("Usar los ejemplos (CAG)", key="opt_use_examples")`;
- `st.toggle("Evaluar la estimación", key="opt_evaluate")`.

Their defaults are set in `st.session_state` the first time. `_chat()` reads the four values when a new message arrives and passes them to `stream_reply(text, options)`, which calls `stream_estimation(text, settings, provider=..., model=..., use_examples=..., evaluate=...)`.

- **Provider list**: `available_providers(settings)`. The providers in `PROVIDERS` without a key get a caption, for example "openai: añade `OPENAI_API_KEY` en `.env`". With a single provider, the selector is still shown, with one option, so the section looks the same either way.
- **Model list**: `model_choices(settings, provider)`, the catalog models of the selected provider with its default model first. For the configured provider that is `LLM_MODEL`, added if it is not in the catalog: the settings accept a non-catalog name that matches no other provider's pattern. For the other provider it is `DEFAULT_MODELS[provider]`.
- **Reset on provider change**: the provider selector is drawn before the model selector. When the stored `opt_model` is not in the new list, it is reset to the provider's default before the model selector is drawn. The same rule covers a stale value, for example when `.env` changed while the session lived. The service checks everything again, so anything that slips through ends in the usual "Configuración no soportada" error, not a crash.
- **Passing `provider` and `model` always**, even when they equal the configured ones. The service accepts them, the request is identical, and the code has one path.
- **Invalid settings**: the selectors cannot be built, because the provider is unknown. The section shows the warning instead (this moves the "Modelo configurado" warning here) and keeps the toggles, so the page still renders. Sending then fails as today, with the configuration error.
- **Alternative rejected: a form with a submit button.** The chat input already is the submit action. A second button would confuse "apply options" with "estimate".

The "Modelo configurado" section disappears: its caption (provider and configured model) moves into the options section, under the selectors.

### 2. Changing an option mid-stream

A widget change reruns the script and stops the stream: the turn is marked interrupted, and the cancellation is logged (change 2). This is Streamlit's model, the same as sending a new message. The alternative, disabling the widgets while streaming, is not possible, because the sidebar is drawn before the stream starts and a stream cannot change widgets drawn earlier in the run. The README mentions it: change options before sending, not while an estimation is being written.

### 3. Metrics summary gains `evaluate` and `created_at`

- `estimation_metrics(result, created_at)` adds:
  - `evaluate`: `result.evaluation is not None`. The service attaches an evaluation exactly when `evaluate=True`, so the flag does not need passing around.
  - `created_at`: an ISO 8601 string with offset. `datetime.now().astimezone()` is taken when the message is accepted, before the stream starts.
- Both are plain strings and booleans, so the summary stays JSON-serialisable.
- The send time is the meaningful "when" for a comparison, and it gives the report file names a stable timestamp: it does not change on each rerun.
- The metrics section adds one caption with the options: "Con ejemplos · Evaluada" or "Sin ejemplos · Sin evaluar". It shows "Sin evaluar" where the score would be.

### 4. `app/report.py`: pure functions, one HTML template

Public API:

```python
@dataclass(frozen=True)
class ReportEntry:
    transcription: str
    estimation: str
    metrics: dict[str, Any]   # the stored summary

def estimation_filename(metrics) -> str
def comparison_filename(count: int, generated_at: datetime) -> str
def estimation_report(entry: ReportEntry) -> str
def comparison_report(entries: list[ReportEntry], *, skipped: int, generated_at: datetime) -> str
```

- **Where it lives.** It holds no Streamlit code, so it can be tested without `AppTest`, and the 300+ lines of HTML helpers stay out of `streamlit_app.py`.
  - It goes in `app/`, next to the code whose data it formats, not in `app/services/`: it is presentation, not part of the estimation flow.
  - The API never imports it. So the Docker image, which has the file but not `markdown`, is unaffected.
  - `_es_number` moves here from `streamlit_app.py`, which imports it, so the number format has one home.
- **HTML building.** The page is built with f-strings and `html.escape()` on every interpolated value. Jinja2 is already installed (a Streamlit dependency), but the template is small, and with f-strings the escaping stays visible at each call site. One `_section(entry, heading_level, anchor)` helper produces the per-estimation block, which both reports use. The comparison adds the summary table and links each row to `#estimacion-N`.
- **Styling.**
  - Inline `<style>`: system font stack, readable width, bordered tables, and a print stylesheet (`@media print`: no background colours, `details` opened).
  - The transcription stays collapsed when printing. A `beforeprint` script could open it, but the CSP blocks scripts, and CSS cannot open a closed `details`. So the print rule only styles it, and the user opens the transcription before printing if they want it on paper. Known limitation, documented in the README.
- **Transcription label (T1, T2…).** A dict from the exact transcription text to its label, filled in conversation order. The texts are compared exactly, not normalised: two pastes that differ only in trailing spaces count as different inputs, which is the honest answer.

### 5. Markdown rendering made safe

`markdown.Markdown(extensions=["tables", "sane_lists", "fenced_code"])`, with:

- **Raw HTML disabled.** The `html_block` preprocessor and the `html` inline pattern are deregistered. Python-Markdown then escapes the raw HTML, which appears as text. Python-Markdown removed its old `safe_mode`, and deregistering these two is the documented replacement.
- **A tree processor** that walks the generated tree:
  - `<a>`: keeps the `href` only when the scheme (case-insensitive, whitespace stripped) is `http`, `https` or `mailto`; otherwise the element becomes a `<span>` with the link text;
  - `<img>`: becomes a `<span>` with its `alt` text.
- **Defence in depth.** The CSP meta element (`default-src 'none'; style-src 'unsafe-inline'`) blocks scripts, remote images, fonts and frames even if something slipped through. Links still work: navigation is not governed by `default-src`.
- **Escaping before rendering is rejected.** Running `html.escape()` on the Markdown source would also break `>` blockquotes and `&` in text. Rendering normally and then sanitising with a general HTML sanitiser (`nh3`, `bleach`) is also rejected: it adds a native dependency for the same result.

A fresh `Markdown` instance per call (or `md.reset()`), because instances keep state between conversions.

### 6. Downloads and clear history in the page

- **Per estimation.** `_render_reply` draws the download button after the Markdown, for replies with `kind == "estimation"` that have `metrics`.
  - The run that streams the reply draws the same button right after `st.write_stream`, through the same helper, so the button appears as soon as the stream ends.
  - Each button gets a stable key, `report-<turn index>`. The index of a turn never changes within a session, except through "Limpiar historial", which removes all turns.
  - Settings: `on_click="ignore"`, `mime="text/html"`, `icon=":material/download:"`.
- **Comparison.** The "Sesión" section is a container created in the sidebar skeleton and filled at the end of the run, like the metrics box, so it includes the estimation just streamed. The button is `disabled` when there is no estimation. Its file name and "generated at" use the time of the run that drew the button: the data must be ready before the click.
- **Clear history.** `st.button("Limpiar historial", on_click=_clear_history)`. The callback runs before the next run and sets `st.session_state.turns = []`. That run then draws the empty chat, the "no estimation yet" metrics and the disabled comparison button. The `opt_*` keys are left alone. If pressed while a stream is running, the rerun stops it: the old run's `finally` writes its interruption note into a turn object that is no longer in the list, so nothing reappears.
- **Cost of rebuilding.** Every run builds the per-estimation HTML of every estimation, plus the comparison. With the typical tens of turns and about 10 KB each, this is milliseconds. Memoising by turn index is not worth the complexity.

### 7. Tests

`tests/test_report.py` (one module per main spec):

- the per-estimation content: values in Spanish format, a Markdown table rendered, the transcription inside `<details>`, "Sin evaluar";
- the file names: both formats, an ASCII-only check, a non-catalog model name with odd characters made safe;
- the comparison: rows, T labels, the skipped count, anchors;
- safety: an HTML-escaped transcription, escaped raw HTML in the estimation, `javascript:` links dropped (also mixed-case and with leading spaces), images to alt text, the CSP present, no external `src`.

Service and API (`tests/test_llm_service.py`, `tests/test_estimations.py`):

- the provider override in both modes;
- the default model per provider;
- a model that doesn't match the requested provider;
- the missing key (no call, message without values);
- `available_providers`;
- the endpoint's 422 mappings and the schema 422 for an unknown provider;
- the option passed through by the router.

`tests/test_streamlit_app.py`, with `AppTest` and the fake streams from `helpers.py`:

- options: the default values; the provider selector with one and with two keys; the model list follows the provider and resets on change; an OpenAI estimation from an Anthropic-configured app; the chosen options reach the fake client (model in the request; system prompt without examples; no evaluation in the stored metrics); the prompt code block follows the toggle; the invalid-settings warning in the options section;
- downloads: a button after the stream and after a rerun, with the expected file name; no button for failed turns; the comparison button disabled with no estimation, enabled otherwise;
- clear history: empties turns, keeps options.

`tests/test_structure.py`: `markdown` in the `ui` group and pinned in `requirements.txt`.

## Risks / Trade-offs

- **[Changing an option during a stream interrupts it]** → Inherent to Streamlit reruns. The turn is clearly marked as interrupted, and the README tells the user to set the options first.
- **[Reports embed the full transcription, which may be confidential]** → The download is an explicit user action, the file never leaves the browser through the app, and the transcription is collapsed. The README says the report contains it.
- **[A report built on every run for every estimation]** → Cheap at the expected sizes. If sessions grow large, cache per turn index in session state.
- **[A per-request provider reaches a second paid account]** → Only when that provider's key is set in `.env`, which is an explicit opt-in. The API was already open to anyone who can reach it (key auth is a planned future change), and choosing a provider doesn't change that.
- **[Python-Markdown deregistration names (`html_block`, `html`) could change]** → The safety tests fail if raw HTML ever renders, and the CSP still blocks scripts.
- **[Download buttons in `AppTest` do not expose the file bytes]** → The content is tested on `app/report.py` directly. The page tests check file names, presence and the enabled state.

## Migration Plan

UI only, plus one `ui` dependency. Steps:

1. `uv add --group ui markdown`;
2. re-export `requirements.txt`;
3. implement.

Turns stored before this change lack `evaluate` and `created_at`; this only matters within a running session, and the report code treats them as unknown ("—"). Rollback: revert the commit and `uv sync`.

## Open Questions

None.
