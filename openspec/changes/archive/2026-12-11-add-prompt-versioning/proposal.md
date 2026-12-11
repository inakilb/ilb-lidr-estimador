# Proposal

## Why

The session 4 brief's bonus asks for real prompt versioning (a deliberate variation next to the existing version, chosen per request with `?prompt_version=`), context from similar projects rendered with a `{% for %}`, and a log of each rendered prompt with its version and a hash. Today the service always uses the default version, every request carries all 7 examples whatever the project, and nothing ties a logged estimation to the exact prompt text.

Instead of the brief's `reference_projects` sent by the client, the backend picks the examples: each example gets a `project_type`, and a new prompt version sends only the examples of the request's type. It is the metadata filter of a RAG pipeline (sessions 7 and 8 will replace it with semantic retrieval) and it keeps the prompt in the backend, as class content 1 asks.

## What Changes

- **New prompt version `v3`, the new default** (`app/prompts/estimation/v3/`): the `v2` instructions, but the system prompt includes only the examples whose `project_type` is the request's. `v1` and `v2` stay unchanged and selectable.
- **`v3/examples.j2`** labels every example with `project_type` (`<example index="N" project_type="...">`) and holds at least three examples per type: the 7 current ones, classified, plus 11 new fictitious ones for the types without enough (`mobile_app`, `data_pipeline`, `internal_tool`, `web_saas`, `ecommerce`), following the same conventions and arithmetic rules. The user reviews the new examples in the code review.
- **`?prompt_version=`** on `POST /api/v1/estimate` and `POST /api/v1/estimate/stream` (any existing version; unknown or invalid names give 422; default `v3`), and on `GET /api/v1/context`. `GET /api/v1/config` lists the available versions.
- `v1` ignores the prompt parameters (it predates them); with `v1` the response still echoes them, and the evaluation runs as for the table format, which `v1` always produces.
- **Render log:** the loader logs `prompt_rendered` (DEBUG) on each real render (version, template, SHA-256 prefix, length, examples included), and `llm_request_started` / `estimation_generated` / `estimation_incomplete` / `estimation_cancelled` carry `system_prompt_sha256` (prefix) and `example_count`, so every request can be traced to its exact prompt even when the rendered text comes from the cache.
- **Chat form:** a "Versión del prompt" selector (values from `/config`, default `v3`); "Ver prompt" and the sidebar follow it, and the sidebar's examples are the ones the prompt sends.
- Docs: README (Spanish) and CLAUDE.md.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `prompt-templates`: version `v3` (examples selected by project type), the version as a loader argument everywhere, examples with an optional `project_type`, default `v3`, the render log.
- `estimation-examples`: `v3`'s dataset (at least three per project type) under the same rules.
- `request-options`: the prompt version chosen per request.
- `llm-estimation-service`: the system prompt of the requested version, with the examples it selects.
- `config-endpoints`: the available versions in `/config`; `/context` per version, with the examples the prompt includes and their type.
- `estimation-evaluation`: `v1` is always evaluated as the table format.
- `structured-logging`: `prompt_rendered`, `system_prompt_sha256` and `example_count`.
- `streamlit-chat`: the version selector in the form; the sidebar shows the prompt and the examples of the selected version.

## Impact

- Code: `app/prompts/loader.py`, new `app/prompts/estimation/v3/`, `app/schemas/prompts.py` (`project_type` on `EstimationExample`), `app/schemas/config.py`, `app/routers/estimations.py`, `app/routers/config.py`, `app/services/llm_service.py`, `api_client.py`, `streamlit_app.py`.
- Cache: the default prompt changes, so entries made with `v2` stop matching for default requests (they still match requests that ask for `v2`).
- Cost: requests with `v3` carry 3 examples instead of 7 (about half the input tokens).
- Tests: `v3` templates and selection, dataset rules on every version's examples, version selection in the routes, logs, chat selector.
