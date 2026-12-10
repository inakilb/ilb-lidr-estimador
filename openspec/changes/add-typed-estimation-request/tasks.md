# Tasks

## 1. Parameters and schemas

- [x] 1.1 Create `app/schemas/parameters.py`: `ProjectType`, `DetailLevel`, `OutputFormat` (`str` enums), frozen `PromptParameters`, `DEFAULT_PROMPT_PARAMETERS` (`web_saas`, `detailed`, `phases_table`); standard library only
- [x] 1.2 `app/schemas/limits.py`: rename to `MIN_DESCRIPTION_CHARS` / `MAX_DESCRIPTION_CHARS` (same values) and update every import
- [x] 1.3 `app/schemas/estimation.py`: `EstimationRequest.description` (same validation, example renamed) and the three required parameters; `EstimationResponse` with `prompt_version` and the parameters, filled by `from_result()`
- [x] 1.4 `app/schemas/results.py`: `EstimationResult.prompt_version` and `parameters`; `app/schemas/providers.py`: `CallInfo.description_chars`
- [x] 1.5 `app/schemas/config.py`: `/config` response with `prompt_version` and `parameters` (values and default per parameter); `/context` response with `prompt_version` and the parameters used

## 2. Prompt version v2

- [x] 2.1 Create `app/prompts/estimation/v2/` from `v1`: `examples.j2` copied as is; `user.j2` with `<project_description>`; `system.j2` with the project type in the role, the `<output_format>` and `<detail_level>` blocks, the examples introduction, and the handling of `<project_description>`
- [x] 2.2 `app/prompts/loader.py`: `DEFAULT_PROMPT_VERSION = "v2"`; `render_system_prompt(use_examples, parameters, version)`, `render_user_message(description, version)`, `render_estimation_prompt(request)`; one context for every template, with `transcription` as an alias of `description` for `v1`
- [x] 2.3 Check that the `v1` snapshots still match with any parameters

## 3. Service

- [x] 3.1 `llm_service`: rename `transcription` to `description` (arguments, internals, `description_chars`); `generate_estimation()` and `stream_estimation()` take `parameters=DEFAULT_PROMPT_PARAMETERS`; `build_system_prompt(use_examples, parameters)` cached; `_call_kwargs()`, the cache key and the OpenAI `prompt_cache_key` (one value per prompt version, parameters and examples variant) use them
- [x] 3.2 Results carry `prompt_version` and `parameters`, also on cache hits (from the request)
- [x] 3.3 Evaluate only for `phases_table` with `medium` or `detailed` (also on hits); otherwise no evaluation and an `estimation_evaluation_skipped` event
- [x] 3.4 Log events: `description_chars`, `prompt_version` and the three parameters in `estimation_generated`, `estimation_incomplete`, `estimation_cancelled` and `llm_request_started`

## 4. Routers

- [x] 4.1 `app/routers/estimations.py`: pass `description` and `PromptParameters` from the request to both routes
- [x] 4.2 `app/routers/config.py`: `/config` adds `prompt_version` and `parameters`; `/context` takes the three optional query parameters (defaults from `DEFAULT_PROMPT_PARAMETERS`, 422 for unknown values) and returns the prompts for them

## 5. Chat, client and reports

- [x] 5.1 `api_client.py`: `stream_estimation()` sends `description` and the parameters; `context()` sends the parameters as query parameters
- [x] 5.2 `streamlit_app.py`: three selectors in "Opciones" (Spanish labels and option names, values and defaults from `/config`), sent with every message; system prompt from `/context` for the selection; 422 warning for `description`; `metrics_from_response()` stores the parameters and the prompt version
- [x] 5.3 `app/report.py`: parameters and prompt version in the per-estimation report; "Parámetros" column in the comparison table

## 6. Samples and CI

- [x] 6.1 `transcripciones/*.json`: `description` plus `project_type` (per content), `detail_level` `detailed`, `output_format` `phases_table`
- [x] 6.2 `scripts/check_live_estimation.py`: read `description` from the request file

## 7. Tests

- [x] 7.1 Update request bodies and field names across the suite (`transcription` → `description`, the three parameters)
- [x] 7.2 `tests/test_prompts.py`: `v2` files; the brief's three checks (description in `<project_description>`; `phases_table` keyword and columns only when requested; assumptions per phase only with `detailed`, four sections with `summary`); project type in the role; every combination renders deterministically; `v1` snapshots unchanged with any parameters; default version `v2`
- [x] 7.3 Endpoint tests: parameters required, unknown values and the old field name rejected with 422, parameters passed and echoed with `prompt_version`, OpenAPI lists them as required enums; stream `done` echoes them
- [x] 7.4 Service tests: parameters reach the prompt and change the cache key and the OpenAI `prompt_cache_key`; evaluation runs only for `phases_table` with `medium`/`detailed`, skipped otherwise with its event; hits echo the parameters
- [x] 7.5 Config and context tests: `parameters` and `prompt_version` in `/config`; `/context` per query parameters, defaults, 422 for unknown values
- [x] 7.6 Chat, client and report tests: selectors with defaults, sent values, prompt per selection, `description` 422 warning; reports show the parameters
- [x] 7.7 `tests/test_schemas.py` / `tests/test_structure.py`: `parameters.py` has only standard-library imports; `v2` paths in the layout check
- [x] 7.8 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`

## 8. Docs

- [x] 8.1 README.md (Spanish): request and response tables, curl examples and manual tests with the new body, the parameters and their effect, when the evaluation runs, prompt version `v2`, chat options, logs
- [x] 8.2 CLAUDE.md: request contract, `app/schemas/parameters.py`, `v2` as default, session 4 list

## 9. Manual checks

- [x] 9.1 With the API running, estimate `transcripciones/tienda-vinos.json` three times (`phases_table`/`detailed`, `line_items`/`medium`, `narrative`/`summary`) and check by hand that each output follows its format and detail level, and that only the first has `validation`
- [x] 9.2 With the API and the chat running, change the three selectors and send a message: the sidebar prompt changes with them and the reply follows them
