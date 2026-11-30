# Tasks

## 1. Metrics per turn

- [ ] 1.1 `estimation_metrics(result) -> dict`: provider, model, the four token counts, cost, `llm_duration_ms`, `first_token_ms`, `use_examples`, `score` and failed check names (or `None` when not evaluated)
- [ ] 1.2 `stream_reply()` stores it as `reply["metrics"]` on successful estimations only
- [ ] 1.3 `_es_number()` helper (Spanish thousands and decimals) and `_latest_metrics(turns) -> (metrics | None, latest_failed: bool)`

## 2. Sidebar

- [ ] 2.1 `main()` split into the sidebar skeleton (metrics container created first), `_chat()` (existing flow) and `render_metrics()` called after `_chat()` returns
- [ ] 2.2 Metrics section: `st.metric` tiles (input total, output, response time in s, cost USD), provider/model and input-breakdown captions, time to first token, score and failed checks; "no estimation yet" info; "last call did not produce an estimation" caption
- [ ] 2.3 Configured model section: provider and model, or `st.warning(describe_config_error(...))`
- [ ] 2.4 System prompt section: expander with its length, `st.code(build_system_prompt(), wrap_lines=True, height=400)`
- [ ] 2.5 CAG context section: subheader with the count, one expander per example (title from the summary), summary caption and estimation Markdown

## 3. Tests

- [ ] 3.1 First load: configured model shown, code block equals `build_system_prompt()`, 7 example expanders with summary and estimation, "no estimation yet" info
- [ ] 3.2 After one estimation (fake stream with known usage): metric values in Spanish format (6.847 input, output, 8,8 s, cost), breakdown caption, score; shown in the same run
- [ ] 3.3 Two estimations: metrics of the second; success then upstream error: "did not produce an estimation" caption and the first one's metrics
- [ ] 3.4 Invalid configuration: warning naming the variable, prompt and examples still shown, no key value in the sidebar
- [ ] 3.5 Stored summary: expected keys; no transcription, estimation text or key
- [ ] 3.6 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`: all pass

## 4. Verification

- [ ] 4.1 You check in the browser: the sidebar shows the model, prompt and examples on load; after an estimation the metrics appear when the stream ends; a second estimation reads the prompt from cache (cache-read tokens in the breakdown)

## 5. Documentation

- [ ] 5.1 README (Spanish), Interfaz de chat: the sidebar sections and what each metric means (input total and parts, response time, time to first token, cost, evaluation); Estado: nivel 3 hecho
- [ ] 5.2 CLAUDE.md: `streamlit_app.py` line mentions the sidebar and `reply["metrics"]`; session 3 step 3 done
