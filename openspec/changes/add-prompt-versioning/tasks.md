# Tasks

## 1. Dataset for v3

- [x] 1.1 Classify the 7 existing examples (`website`: real estate landing, corporate site, Joomla migration; `ecommerce`: both WooCommerce shops; `web_saas`: subscription MVP; `internal_tool`: inventory platform)
- [x] 1.2 Write the 11 new fictitious examples (English, the dataset conventions): 1 `ecommerce`, 2 `web_saas`, 2 `internal_tool`, 3 `mobile_app`, 3 `data_pipeline`; generate their task tables, totals and duration with a script from task lists, so the arithmetic is right by construction
- [x] 1.3 Create `app/prompts/estimation/v3/examples.j2`: the 18 examples, plain text, each `<example index="N" project_type="...">`, grouped by type

## 2. Loader and templates

- [x] 2.1 `app/schemas/prompts.py`: `EstimationExample.project_type: ProjectType | None = None`
- [x] 2.2 `app/prompts/loader.py`: parse the optional `project_type` attribute (unknown value -> `MalformedExamplesError`); `select_examples(version, project_type)`, `available_versions()`, `uses_parameters(version)`; `render_system_prompt()` passes `examples` (the selection) to every system template; `DEFAULT_PROMPT_VERSION = "v3"`; `prompt_rendered` DEBUG log (version, template, 16-hex SHA-256, chars, example count for system)
- [x] 2.3 Create `app/prompts/estimation/v3/system.j2` (v2's instructions; the examples rendered from `examples` with a `{% for %}`, renumbered) and `v3/user.j2` (as v2's)
- [x] 2.4 Check that the `v1` snapshots and the `v2` prompts are unchanged

## 3. Service, routes and config

- [x] 3.1 `llm_service`: `prompt_version` argument (default `DEFAULT_PROMPT_VERSION`) in `generate_estimation()` / `stream_estimation()` and through the call, cache key and OpenAI `prompt_cache_key`; results carry it; `UnknownPromptVersionError` raised before any call; the evaluation rule uses `uses_parameters()`
- [x] 3.2 Per-request logs: `system_prompt_sha256` (16 hex) and `example_count` in `llm_request_started`, `estimation_generated`, `estimation_incomplete` and `estimation_cancelled`
- [x] 3.3 `app/routers/estimations.py`: `prompt_version` query parameter on both routes, 422 for an unknown or invalid version (OpenAPI documented)
- [x] 3.4 `app/routers/config.py` and `app/schemas/config.py`: `/config` adds `prompt_versions`; `/context` takes `prompt_version` and returns the selected examples with their `project_type`

## 4. Chat

- [x] 4.1 `api_client.py`: `stream_estimation()` sends `prompt_version` as a query parameter; `context()` passes it too
- [x] 4.2 `streamlit_app.py`: "Versión del prompt" selector in the form (values and default from `/config`); sent with "Estimar"; the sidebar asks `/context` for the submitted version and shows it in the caption; the CAG context lists the selected examples with their type

## 5. Tests

- [x] 5.1 `tests/test_prompts.py`: `v3` files; only examples of the type, renumbered; every type has 3 or more; `uses_parameters`, `available_versions`; `prompt_rendered` event (fields, hash, no text); default `v3`; `v1`/`v2` unchanged
- [x] 5.2 `tests/test_examples.py`: the dataset rules (structure, arithmetic, duration, English) on every example of every version; `v3` has 18 examples, 3 or more per type, and contains the 7 of `v1` unchanged
- [x] 5.3 Routes and service: `?prompt_version=` on both routes (chosen, default, unknown/invalid 422 without LLM call), echoed; cache key and OpenAI key per version; `v1` evaluated with any parameters; log fields `system_prompt_sha256` and `example_count`
- [x] 5.4 Config, context, client and chat: `prompt_versions`; `/context?prompt_version=`; examples per type with `project_type`; version selector, sent value, sidebar caption and examples
- [x] 5.5 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`

## 6. Docs

- [x] 6.1 README.md (Spanish): versions table (v1, v2, v3), `?prompt_version=`, the example selection by type (a preview of RAG), the render log and the prompt hash, the form's version selector
- [x] 6.2 CLAUDE.md: v3 and the loader functions, default version, session 4 list

## 7. Manual checks

- [x] 7.1 With the API running, estimate `transcripciones/tienda-vinos.json` with `v2` and `v3` (same parameters): `v3` sends 3 examples (fewer input tokens), both follow the format; and a `mobile_app` request with `v3` gets the mobile examples (check `example_count` and `system_prompt_sha256` in the log)
- [x] 7.2 The user reviews the 11 new examples (scope, hours, team) in the code review
- [x] 7.3 With the API and the chat running, change the version in the form and press "Ver prompt": the sidebar prompt and examples follow it
