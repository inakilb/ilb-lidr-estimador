# Tasks

## 1. Metrics per turn

- [x] 1.1 `estimation_metrics(result) -> dict`: provider, model, the four token counts, cost, `llm_duration_ms`, `first_token_ms`, `use_examples`, `score` and failed check names (or `None` when not evaluated)
- [x] 1.2 `stream_reply()` stores it as `reply["metrics"]` on successful estimations only
- [x] 1.3 `_es_number()` helper (Spanish thousands and decimals) and `latest_metrics(turns) -> (metrics | None, latest_failed: bool)`

## 2. Sidebar

- [x] 2.1 `main()` split into the sidebar skeleton (metrics container created first), `_chat()` (existing flow) and `render_metrics()` called after `_chat()` returns
- [x] 2.2 Metrics section: `st.metric` tiles (input total, output, response time in s, cost USD), provider/model and input-breakdown captions, time to first token, score and failed checks; "no estimation yet" info; "last call did not produce an estimation" caption
- [x] 2.3 Configured model section: provider and model, or `st.warning(describe_config_error(...))`
- [x] 2.4 System prompt section: expander with its length, `st.code(build_system_prompt(), wrap_lines=True, height=400)`
- [x] 2.5 CAG context section: subheader with the count, one expander per example (title from the summary), summary caption and estimation Markdown

## 3. Tests

- [x] 3.1 First load: configured model shown, code block equals `build_system_prompt()`, 7 example expanders with summary and estimation, "no estimation yet" info
- [x] 3.2 After one estimation (fake stream with known usage): metric values in Spanish format (6.847 input, output, cost; response time in seconds with one decimal), breakdown caption, score; shown in the same run
- [x] 3.3 Two estimations: metrics of the second; success then upstream error: "did not produce an estimation" caption and the first one's metrics
- [x] 3.4 Invalid configuration: warning naming the variable, prompt and examples still shown, no key value in the sidebar
- [x] 3.5 Stored summary: expected keys; no transcription, estimation text or key
- [x] 3.6 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`: all pass

## 4. Verification

- [x] 4.1 You check in the browser: the sidebar shows the model, prompt and examples on load; after an estimation the metrics appear when the stream ends; a second estimation reads the prompt from cache (cache-read tokens in the breakdown)

## 5. Documentation

- [x] 5.1 README (Spanish), Interfaz de chat: the sidebar sections and what each metric means (input total and parts, response time, time to first token, cost, evaluation); Estado: nivel 3 hecho
- [x] 5.2 CLAUDE.md: `streamlit_app.py` line mentions the sidebar and `reply["metrics"]`; session 3 step 3 done
