# Tasks

## 1. Dependency and configuration files

- [x] 1.1 `uv add --group ui streamlit` with `[tool.uv] default-groups = ["dev", "ui"]`, then re-export `requirements.txt` with the `uv export` command from CLAUDE.md
- [x] 1.2 `.streamlit/config.toml`: `server.headless = true`, `browser.gatherUsageStats = false`, `client.showErrorDetails = "none"`
- [x] 1.3 `.gitignore`: add `.streamlit/secrets.toml`; `.dockerignore`: add `streamlit_app.py` and `.streamlit`
- [x] 1.4 `Dockerfile`: `uv sync --locked --no-default-groups --no-install-project`, so Streamlit stays out of the image (229 MB, not 1 GB); `tests/test_docker.py` updated

## 2. Chat app

- [x] 2.1 `streamlit_app.py`: page config and title, short description of what to paste, `st.session_state.messages` initialised and redrawn on every rerun (`st.chat_message`, Markdown for estimations, `st.error` for error replies)
- [x] 2.2 `validate_transcription(text)` using `EstimationRequest`; Spanish message built from `MIN_TRANSCRIPTION_CHARS` / `MAX_TRANSCRIPTION_CHARS`, input not echoed
- [x] 2.3 Lazy `get_settings()` on submit; `ValidationError` shown with `describe_config_error()`; `configure_logging()` once per process via `@st.cache_resource`
- [x] 2.4 `estimate(text)`: `generate_estimation(text, settings)` inside `st.spinner`; the error-to-message mapping from the design (retryable hint included); `ui_estimation_failed` log event with `error_type` only
- [x] 2.5 `st.chat_input` handler: append the user message, validate, estimate, append the assistant reply, so each transcription is sent alone

## 3. Tests

- [x] 3.1 `tests/test_streamlit_app.py` with `AppTest.from_file`: the app renders with no `.env`; a valid transcription shows the user message and the fake estimation; the LLM call has `build_system_prompt()` as system prompt and only that transcription as user message
- [x] 3.2 Two transcriptions in a row: both exchanges visible in order; the second call contains neither the first transcription nor the first estimation
- [x] 3.3 Too short and too long input: explanatory reply, no LLM call
- [x] 3.4 Missing API key: error names `ANTHROPIC_API_KEY`, no LLM call; upstream error (retryable and not) and incomplete estimation: error reply, no traceback, chat still usable for the next message
- [x] 3.5 Secrecy: the fake key and the transcription text appear neither in the rendered error elements nor in the captured log; `streamlit_app.py` contains no key
- [x] 3.6 `tests/test_structure.py` (or equivalent): `streamlit_app.py` exists at the root; dependency test checks `streamlit` in the default `ui` group and in `requirements.txt`
- [x] 3.7 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`: all pass

## 4. CI

- [x] 4.1 `.github/workflows/ci.yml`, `test` job: start `streamlit run streamlit_app.py` headless with dummy keys, poll `/_stcore/health` (30 s), check `/` answers 200, show `streamlit.log` on failure, kill the process in an `always()` step; header comment updated
- [x] 4.2 Run `uv run pytest tests/test_ci_workflow.py` (pinned actions still valid)

## 5. Verification

- [ ] 5.1 Local run: `uv run streamlit run streamlit_app.py` with the real `.env`; paste `transcripciones/curso-landing.json`'s transcription and get an estimation (live, about $0.01); paste a second one and check both stay on screen; paste a short text and check the validation reply
- [x] 5.2 The service's log events appear in the Streamlit terminal, without the key or the transcription

## 6. Documentation

- [x] 6.1 README (Spanish): new section "Interfaz de chat (Streamlit)": how to run it, one transcription per message, keys from `.env` (restart after changing it), local use only; Estructura and Tests y CI updated
- [x] 6.2 CLAUDE.md: `streamlit_app.py` and `.streamlit/config.toml` in the layout, the `streamlit run` command, branch `feature/sesion-03`, session 3 steps
- [x] 6.3 `openspec/config.yaml` context: session 3 and the Streamlit UI
