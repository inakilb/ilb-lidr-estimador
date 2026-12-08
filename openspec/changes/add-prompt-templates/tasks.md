# Tasks

## 1. Snapshots of the current prompts (before any code change)

- [ ] 1.1 Write `tests/fixtures/prompts/v1/system_with_examples.txt`, `system_without_examples.txt` and `user_message.txt` by running the current `build_system_prompt(True)`, `build_system_prompt(False)` and `build_user_message()` (fixed sample transcription with `<`, `&` and quotes, also stored as a fixture), with no trailing newline added
- [ ] 1.2 Check the snapshot files are LF-only and byte-identical to what the current code returns
- [ ] 1.3 With Redis and the API running on the current code, request one estimation for `transcripciones/tienda-vinos.json`, so its response is stored in the cache (one real LLM call)

## 2. Dependency

- [ ] 2.1 `uv add jinja2` (runtime dependency) and re-export `requirements.txt` with hashes
- [ ] 2.2 Check `uv sync --locked` and that `requirements.txt` pins `jinja2`

## 3. Templates, examples and loader

- [ ] 3.1 Create `app/prompts/estimation/v1/examples.j2` with the current `<examples>` block, written from `ESTIMATION_EXAMPLES` by the current formatting code (plain text, no Jinja syntax)
- [ ] 3.2 Create `app/prompts/estimation/v1/system.j2` (intro with or without examples, rules, output format with the language note only with examples, missing information, transcription handling, `{% include %}` of `examples.j2` when `use_examples`)
- [ ] 3.3 Create `app/prompts/estimation/v1/user.j2` wrapping the transcription in `<transcription>` tags plus the closing instruction
- [ ] 3.4 Create `app/schemas/prompts.py` with the frozen data class `EstimationExample(meeting_summary, estimation)`
- [ ] 3.5 Create `app/prompts/loader.py`: Jinja2 environment (`FileSystemLoader(app/prompts)`, `StrictUndefined`, `trim_blocks`, `lstrip_blocks`, `autoescape=False`, `keep_trailing_newline=False`), `DEFAULT_PROMPT_VERSION = "v1"`, `UnknownPromptVersionError`, version validation (`^v[1-9][0-9]*$` and existing folder, before loading), `render_system_prompt()`, `render_user_message()` (empty check, strip), `render_estimation_prompt(request: EstimationRequest)`, `load_examples()` (parse, validate indexes and block count, cached per version)
- [ ] 3.6 Create `app/prompts/__init__.py` re-exporting the loader's public names

## 4. Callers move to the loader; app/context deleted

- [ ] 4.1 `build_system_prompt()` (keeps `lru_cache`) and `build_user_message()` call the loader; remove `INTRO_WITH_EXAMPLES`, `INTRO_WITHOUT_EXAMPLES`, `INSTRUCTIONS`, `EXAMPLES_LANGUAGE_MARKER`, `EXAMPLES_LANGUAGE_NOTE` and the examples import; update the module docstring
- [ ] 4.2 `app/routers/config.py`: build `examples` from `load_examples()`; check `GET /api/v1/context` returns the same prompts and examples as before
- [ ] 4.3 Delete `app/context/__init__.py` and `app/context/examples.py`; check nothing imports `app.context`

## 5. Tests

- [ ] 5.1 New `tests/test_prompts.py`: snapshot equality for the three texts; examples present / absent (no reference to examples without them); markup in the transcription unescaped; empty transcription raises before rendering; `render_estimation_prompt()` returns the pair for an `EstimationRequest`; deterministic rendering; `StrictUndefined` raises on a missing variable; unknown version `v9` and invalid names (`../config`, `v1/../v1`, `V1`, `latest`) raise; `system.j2` includes `examples.j2` and holds no example text; `examples.j2` has no Jinja syntax; `load_examples()` returns 7 entries that appear in order in the prompt, and rejects a malformed file (missing `<estimation>`, skipped index) with an error naming the version
- [ ] 5.2 `tests/test_examples.py`: read the dataset with `load_examples("v1")` (count, coverage, language, sections, arithmetic, duration) and check that `app/context/` does not exist
- [ ] 5.3 Adapt the tests that use `ESTIMATION_EXAMPLES` or the removed constants (`tests/test_cache.py`, `tests/test_llm_service.py`, `tests/test_config_endpoints.py`, `tests/test_streamlit_app.py`) to use the loader
- [ ] 5.4 `tests/test_structure.py`: replace the `app/context/` paths with the `app/prompts/` paths in `REQUIRED_PATHS` and the import check
- [ ] 5.5 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`

## 6. Docker

- [ ] 6.1 Build the image and render the system prompt and `load_examples()` inside the container (`python -c` with the loader), confirming the templates are copied and `jinja2` is installed without default groups

## 7. Docs

- [ ] 7.1 README.md (Spanish): section on the versioned prompt templates (where the prompt and the examples live, how to change them, why a new version instead of editing `v1`, the snapshot tests); remove references to `app/context/examples.py`
- [ ] 7.2 CLAUDE.md: `app/prompts/` and `app/schemas/prompts.py` in the target architecture, `app/context/` removed, request flow, step 3 note (examples now in `examples.j2`), branch `feature/sesion-04`, session 4 change list
- [ ] 7.3 `openspec/config.yaml`: project context updated to session 4 (templates, layout without `app/context/`, current stack)

## 8. Manual check

- [ ] 8.1 With the refactored code, request the same estimation as in 1.3: the response has `cache.status` `hit` (same key, because the prompt is unchanged)
