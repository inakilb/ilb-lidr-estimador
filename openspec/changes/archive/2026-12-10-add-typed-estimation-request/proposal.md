# Proposal

## Why

Session 4 (brief parts 1 and 3, class content 1) turns the request from free text into typed parameters: the user no longer writes the prompt, they choose what kind of project it is, how much detail they want and in which format, and the backend composes the prompt from those parameters. Today `POST /api/v1/estimate` takes only `transcription` plus technical options, and the prompt always asks for the same full output. This change adds the brief's contract (`description`, `project_type`, `detail_level`, `output_format`, and `prompt_version` in the response) on top of the prompt templates from `add-prompt-templates`.

## What Changes

- **BREAKING:** the request field `transcription` is renamed `description` (the brief's name), in the API, the stream route, the chat, the sample files and the CI live check. Limits stay at 50 to 50,000 characters (the brief says 20 to 2,000; meeting transcriptions in this project reach 33,000).
- **BREAKING:** three required request fields, defined as enums in a new `app/schemas/parameters.py`:
  - `project_type`: `mobile_app`, `web_saas`, `internal_tool`, `data_pipeline` (the brief's), plus `website` and `ecommerce` (this project's examples and samples);
  - `detail_level`: `summary`, `medium`, `detailed`;
  - `output_format`: `phases_table`, `line_items`, `narrative`.
- New prompt version **`v2`** (`app/prompts/estimation/v2/`), now the default: `v1` is kept unchanged with its snapshots. `v2` adds the project type to the role, one block per output format and one per detail level, and wraps the description in `<project_description>` (the brief's block). Its examples are a copy of `v1`'s.
- Responses (`/estimate`, the stream's `done` event) add `prompt_version`, `project_type`, `detail_level` and `output_format`.
- The automatic evaluation runs only where its rules apply: `phases_table` with `medium` or `detailed` detail (the seven-section format it checks). Otherwise `validation` is `null`, and the skip is logged.
- `GET /api/v1/config` lists the parameters' values and defaults and the prompt version; `GET /api/v1/context` takes the three parameters as optional query parameters and returns the prompts for them.
- The chat's "Opciones" section gets three selectors (Spanish labels) and sends them; its 422 warning reads the `description` error. The HTML reports show the parameters and the prompt version.
- Logs: `transcription_chars` becomes `description_chars`; estimation events add the prompt version and the three parameters.
- Docs (README, CLAUDE.md) and the sample request files are updated.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `estimate-endpoint`: request (`description`, three required parameters) and response (`prompt_version`, parameters).
- `estimate-stream-endpoint`: same body as `/estimate`.
- `request-options`: the optional fields now sit next to `description` and the three required parameters; adds the prompt parameters requirement.
- `prompt-templates`: version `v2` (layout, parameter blocks, default version), loader signatures with the parameters and `description`.
- `llm-estimation-service`: messages built from the description and the parameters with prompt version `v2`; the result echoes them.
- `response-cache`: the parameters change the key (through the prompt).
- `config-endpoints`: parameter values and defaults in `/config`; `/context` per parameters.
- `estimation-evaluation`: when the evaluation runs.
- `estimation-examples`: each prompt version owns its copy of the examples (`v2` starts with `v1`'s).
- `streamlit-chat`: the three selectors, the prompt shown for them, the `description` validation warning.
- `estimation-report`: parameters and prompt version in both reports.
- `structured-logging`: renamed and added event fields.
- `service-verification`: sample files with `description` and the parameters.

## Impact

- Code: `app/schemas/parameters.py` (new), `app/schemas/estimation.py`, `app/schemas/limits.py`, `app/schemas/results.py`, `app/schemas/providers.py`, `app/schemas/config.py`, `app/prompts/loader.py`, new `app/prompts/estimation/v2/`, `app/services/llm_service.py`, `app/routers/estimations.py`, `app/routers/config.py`, `app/report.py`, `streamlit_app.py`, `api_client.py`, `scripts/check_live_estimation.py`.
- Clients: any client sending `transcription` gets 422 until it sends `description` and the three parameters. The response keeps every existing field.
- Cache: entries made with `v1` stop matching (the prompt changes), as intended; nothing is migrated.
- Tests: most modules change their request bodies; new template tests for `v2` (the brief's three checks).
- No new dependency.
