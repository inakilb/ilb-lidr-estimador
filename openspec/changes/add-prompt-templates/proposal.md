# Proposal

## Why

Session 4 asks for the prompt to move out of the code. Today the system prompt is a set of Python string constants in `app/services/llm_service.py` (`INTRO_WITH_EXAMPLES`, `INSTRUCTIONS`, a text marker replaced at run time) and the CAG examples are a Python list in `app/context/examples.py`, so changing either means editing Python, and there is no notion of a prompt version. The course treats the prompt as a software artifact: versioned Jinja2 templates under `app/prompts/`, rendered by a loader, tested without calling the LLM. The examples are part of that artifact and will be versioned with it (a future version may use other examples), so they move into the templates too. This change does that first step as a pure refactor, so the following session 4 changes (typed request, form, prompt versions) build on templates instead of f-strings.

Depends on `extract-service-models`, which takes the data classes out of the services so the loader can import `EstimationRequest` without an import cycle.

## What Changes

- New `app/prompts/` package: `loader.py` and the templates of version `v1` in `app/prompts/estimation/v1/` (`system.j2`, `user.j2`, `examples.j2`, the last one included by `system.j2`).
- **The examples move into `app/prompts/estimation/v1/examples.j2`** as plain text (the current `<examples>` block, unchanged). **BREAKING (internal):** `app/context/` (`__init__.py`, `examples.py`, `ESTIMATION_EXAMPLES`) is deleted, as in the course's session 4.
- The loader renders the system prompt (with or without the examples) and the user message with Jinja2 (`StrictUndefined`, `trim_blocks`, `lstrip_blocks`, no autoescaping), and exposes `render_estimation_prompt(request, version="v1") -> (system, user)` taking an `EstimationRequest`, as the session 4 brief asks, plus one function per message.
- `load_examples(version="v1")` reads a version's examples back from `examples.j2` as a list of `EstimationExample` (a new data class in `app/schemas/prompts.py`), for `GET /api/v1/context`, the chat sidebar (through that endpoint) and the dataset tests.
- Prompt versions are named `v<number>` and must exist as a folder; any other name is rejected before a file is read.
- The rendered `v1` prompts are **byte-for-byte identical** to the current ones. Snapshots of the current prompts are taken before the refactor and checked by tests, so response cache keys (a hash of what the LLM sees) and the providers' prompt caches stay valid.
- `build_system_prompt()` and `build_user_message()` in `llm_service` delegate to the loader; the prompt constants are removed from Python.
- `jinja2` becomes a declared runtime dependency.
- Docs: README (Spanish) section on the prompt templates; CLAUDE.md and `openspec/config.yaml` updated for session 4, the new layout and the `feature/sesion-04` branch.

No API change: `POST /api/v1/estimate`, the stream route, `GET /api/v1/context` (same examples, same prompts) and the chat behave exactly as before.

## Capabilities

### New Capabilities

- `prompt-templates`: versioned Jinja2 prompt templates and the loader that renders them (layout, rendering options, version names, the `v1` snapshot, the examples kept in `examples.j2` and read back with `load_examples()`).

### Modified Capabilities

- `llm-estimation-service`: the system prompt and the user message are rendered from the templates of prompt version `v1`; the examples come from `examples.j2`.
- `estimation-examples`: the dataset lives in `app/prompts/estimation/v1/examples.j2` and is read with `load_examples()`, instead of `ESTIMATION_EXAMPLES` in `app/context/examples.py`.
- `config-endpoints`: `GET /api/v1/context` lists the examples of the default prompt version.
- `request-options`: the prompt without examples contains none of the version's examples.
- `project-structure`: the required layout drops `app/context/` and adds `app/prompts/`; `jinja2` is a declared runtime dependency.
- `ci-pipeline`: the folder structure check follows the new layout.

## Impact

- Code: new `app/prompts/` (package, loader, three templates) and `app/schemas/prompts.py`; `app/context/` deleted; `app/services/llm_service.py` loses its prompt constants and delegates to the loader; `app/routers/config.py` reads the examples with `load_examples()`.
- Tests: new `tests/test_prompts.py` and snapshot files in `tests/fixtures/prompts/v1/`; `tests/test_examples.py` reads the examples from the template; tests that used `ESTIMATION_EXAMPLES` or the removed constants are adapted; `tests/test_structure.py` lists the new layout.
- Dependencies: `jinja2` declared (already installed through LiteLLM), `uv.lock` and `requirements.txt` refreshed.
- Docker: the templates live under `app/`, which the image already copies; the build is checked.
- Docs: README.md, CLAUDE.md, `openspec/config.yaml`.
