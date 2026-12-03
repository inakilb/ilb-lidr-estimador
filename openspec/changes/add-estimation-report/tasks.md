# Tasks

## 1. Dependency

- [x] 1.1 `uv add --group ui markdown`, then re-export `requirements.txt` (`uv export --no-hashes --no-emit-project --no-dev --format requirements-txt -o requirements.txt`)
- [x] 1.2 `tests/test_structure.py`: `markdown` declared in the `ui` group and pinned in `requirements.txt`

## 2. Report module (`app/report.py`)

- [x] 2.1 Move `_es_number` here (public `es_number`), import it in `streamlit_app.py`
- [x] 2.2 Safe Markdown renderer: `tables`, `sane_lists`, `fenced_code`; raw HTML preprocessor and inline pattern deregistered; tree processor keeping only `http`/`https`/`mailto` links and turning images into their alt text; fresh instance per call
- [x] 2.3 `ReportEntry`, `estimation_filename(metrics)`, `comparison_filename(count, generated_at)` (lowercase ASCII, digits, dots, hyphens only)
- [x] 2.4 Page shell: `lang="es"`, CSP meta element, inline CSS (tables, readable width, print rules), no external resources
- [x] 2.5 `estimation_report(entry)`: title and date, provider, model and options, metrics block (Spanish format, "—" for missing values, "Sin evaluar"), rendered estimation, transcription in a closed `<details>`, every value escaped
- [x] 2.6 `comparison_report(entries, skipped=, generated_at=)`: header with counts, summary table with T labels and links to `#estimacion-N`, one section per estimation

## 3. Chat options

- [x] 3.1 "Opciones" section (replaces "Modelo configurado"): model selector with the provider's catalog models (configured `LLM_MODEL` first, reset when the stored value is no longer offered), provider and configured model as help text, two toggles; defaults in `st.session_state`; configuration warning in place of the selector when the settings are invalid
- [x] 3.2 `_chat()` reads the options when a message arrives, `stream_reply(text, options, created_at)` passes `model`, `use_examples` and `evaluate` to `stream_estimation()`
- [x] 3.3 `estimation_metrics()` adds `evaluate` and `created_at`; the metrics section shows the options caption and "Sin evaluar" when not evaluated
- [x] 3.4 The system prompt section shows `build_system_prompt(use_examples)`; the CAG context section notes when the examples are not sent

## 4. Downloads and history

- [x] 4.1 Per-estimation download button (`on_click="ignore"`, key `report-<index>`) in `_render_reply` and right after the stream
- [x] 4.2 "Sesión" sidebar container filled at the end of the run: comparison download button (disabled with no estimation) and "Limpiar historial" button with an `on_click` callback that empties `turns` and keeps the `opt_*` keys

## 5. Tests

- [x] 5.1 `tests/test_report.py`: per-estimation content, file names, comparison table (T labels, skipped count, anchors), safety (escaped transcription, raw HTML as text, `javascript:` links in mixed case and with spaces, images to alt text, CSP, no external `src`)
- [x] 5.2 `tests/test_streamlit_app.py`: option defaults and model list per provider; options reach the fake client (model, prompt without examples, no evaluation); prompt block follows the toggle; invalid settings warning in the options section; existing sidebar tests updated for the moved model caption
- [x] 5.3 `tests/test_streamlit_app.py`: download button after the stream and after a rerun with the expected file name; none for failed turns; comparison button disabled and enabled; clear history empties turns and keeps options
- [x] 5.4 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`: all pass

## 6. Verification

- [x] 6.1 You check in the browser: estimate a transcription with the defaults, then the same one without examples and with the other model; download one report and the comparison; open them offline (tables, collapsed transcription, T1 on the repeated rows); "Limpiar historial" empties the chat and keeps the options

## 7. Documentation

- [x] 7.1 README (Spanish), Interfaz de chat: "Opciones" (what each one does, set them before sending), "Informes" (contents, file names, the transcription is included, nothing stored on the server, print limitation), "Limpiar historial"; Estado: extra hecho; test count
- [x] 7.2 CLAUDE.md: `app/report.py` in the layout, `streamlit_app.py` line (options, downloads, clear history), `markdown` in the `ui` group, session 3 step 4 done

## 8. Provider per request (service and API)

- [ ] 8.1 `ProviderNotConfiguredError(LLMServiceError)`; `available_providers(settings)`; `_prepare()` / `_resolve_settings()` take `provider`: effective provider, key check, default model per provider (`LLM_MODEL` for the configured one, `DEFAULT_MODELS` for the other), model checked against that provider; `generate_estimation()` and `stream_estimation()` accept `provider`
- [ ] 8.2 `EstimationRequest.provider: LLMProvider | None` with description; `model` description updated; router passes `provider` and maps `ProviderNotConfiguredError` to 422 (module docstring and OpenAPI responses updated)
- [ ] 8.3 Tests: service (override in both modes, default model per provider, mismatched model, missing key with no call and no value in the message, available providers order); endpoint (`provider` passed through, 422 for missing key, schema 422 for an unknown provider, OpenAPI lists `provider`)

## 9. Provider in the chat

- [ ] 9.1 "Proveedor" selector (`opt_provider`, `available_providers`, configured first), caption naming providers without a key; `model_choices(settings, provider)`; model reset to the provider's default when not offered; `provider` passed to `stream_estimation()`
- [ ] 9.2 Comparison report: provider column in the summary table
- [ ] 9.3 Tests: one key (single option, caption with the missing variable), both keys (order, default), provider change resets the model, OpenAI estimation from an Anthropic-configured app (fake OpenAI stream, stored `provider`), comparison provider column; run `uv run pytest`, `uv run ruff check .`, `uv run ruff format --check .`
- [ ] 9.4 You check in the browser: switch to OpenAI, estimate the same transcription with both providers, download the comparison (provider column, both rows T1)
- [ ] 9.5 Docs: README (Opciones de la petición: `provider` row and example; Interfaz de chat: Opciones with the provider; test count) and CLAUDE.md (request flow options, `ProviderNotConfiguredError`, chat options)
