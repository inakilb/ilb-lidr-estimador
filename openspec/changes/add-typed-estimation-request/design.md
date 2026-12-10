# Design

## Context

After `add-prompt-templates`, the prompt lives in `app/prompts/estimation/v1/` and the service renders it with `use_examples` only. The request (`EstimationRequest`) has `transcription` plus the options `use_examples`, `evaluate`, `use_cache`, `provider` and `model`. The output is always the same Spanish Markdown estimation with seven sections and a task table, and `evaluate_estimation()` checks exactly that format.

The session 4 brief defines the contract: `description` (20 to 2,000 characters), `project_type` (four values), `detail_level` and `output_format` (three each), and `EstimationResponse {text, prompt_version}`. The system template has a block per `output_format` and per `detail_level`; the user template wraps the description in `<project_description>`. The course branch renamed the field and made the enums required.

Decisions taken with the user before this design: rename to `description`; the three parameters are required and the chat gets selectors for them until the chat-to-form change; `ProjectType` adds `website` and `ecommerce`; the parameterised prompt is a new version `v2`, which becomes the default.

## Goals / Non-Goals

**Goals:**

- The brief's request contract, with this project's limits and two extra project types.
- A `v2` prompt whose output format and detail level follow the parameters, with the brief's template tests.
- Every client (API, stream route, chat, reports, samples, CI live check) speaks the new contract.
- The evaluation only judges outputs it can judge.

**Non-Goals:**

- No `st.form` yet (next change, `chat-to-estimation-form`); the chat keeps its chat input and gains three selectors.
- No per-request `prompt_version` selection (the brief's bonus, a later change): the service always uses the default version.
- No structured output, guardrails or semantic cache (live session).
- No new evaluator for `line_items`, `narrative` or `summary` (structured output will replace the text evaluator).

## Decisions

### Parameters as enums in their own module

`app/schemas/parameters.py` defines `ProjectType`, `DetailLevel` and `OutputFormat` (`str` enums, values as in the brief plus `website` and `ecommerce`) and a frozen dataclass `PromptParameters(project_type, detail_level, output_format)`, with `DEFAULT_PROMPT_PARAMETERS = (web_saas, detailed, phases_table)`.

Why a module of its own: `EstimationRequest` (`schemas/estimation.py`) and `EstimationResult` (`schemas/results.py`) both need the enums, and `estimation.py` already imports `results.py`; a third module avoids a cycle and keeps it dependency-free (standard library only).

`DEFAULT_PROMPT_PARAMETERS` is not an API default (the API requires the three fields). It is used where no request exists: `GET /api/v1/context` without query parameters, the defaults `/config` suggests to the chat, and the service's keyword default so internal callers and tests do not have to pass parameters. `phases_table` + `detailed` is the format closest to today's output; `web_saas` is the brief's generic web type.

### Request contract

`EstimationRequest`:

- `description`: the current `transcription` rules under the new name (trimmed, 50 to 50,000 characters, example in the schema). `MIN/MAX_TRANSCRIPTION_CHARS` become `MIN/MAX_DESCRIPTION_CHARS` in `schemas/limits.py`. Keeping 50,000 instead of the brief's 2,000 is deliberate: `reunion-larga-restaurantes.json` has 33,000 characters, and the brief's later sessions use 80,000 in the course code.
- `project_type`, `detail_level`, `output_format`: required, no default. A missing or unknown value is a 422 listing the allowed values (Pydantic's enum error).
- The options stay optional with their defaults.

Unknown fields are still ignored, so an old client sending only `transcription` gets 422 for the missing `description`, not a silent default.

### Prompt version v2

`app/prompts/estimation/v2/` holds `system.j2`, `user.j2` and `examples.j2`. `v1` is not touched (its snapshots keep passing). `DEFAULT_PROMPT_VERSION` becomes `"v2"`, and the service always renders the default version.

`v2/system.j2`, in English instructions with Spanish output, as `v1`:

- role: "...an expert software estimator ... with experience in {{ project_type | replace('_', ' ') }} projects";
- the same rules block;
- `<output_format>` with the keyword of the requested format:
  - `phases_table`: today's format, the task table `Tarea | Horas | Coste (EUR)` with the rows ordered by delivery phase;
  - `line_items`: the task breakdown as a numbered list, each item with the task, the role, the hours and the cost;
  - `narrative`: the task breakdown as prose, one short paragraph per phase with hours and cost inline, no tables or lists in that section;
- `<detail_level>`:
  - `summary`: only `Desglose de tareas`, `Totales`, `Equipo recomendado` and `Duración estimada`;
  - `medium`: the seven sections, with one to three bullets in `Supuestos`, `Fuera de alcance` and `Riesgos`;
  - `detailed`: the seven sections, with the assumptions listed per phase and at least three risks, each with its mitigation;
- the examples (when `use_examples`), introduced as a reference for rigour, rules and figures, to be adapted to the requested format and detail;
- missing information and description handling, now about the `<project_description>` tags.

`v2/user.j2`: `<project_description>`, the description, `</project_description>`, and the closing instruction. `v2/examples.j2` is a copy of `v1/examples.j2`: each version owns its examples, so they can diverge later.

Alternatives: editing `v1` (rejected by the user: it breaks the versioning rule and the snapshots); making the parameters optional in the template with `v1`-identical defaults (still an edit of `v1`).

### Loader

```python
render_system_prompt(use_examples=True, parameters=DEFAULT_PROMPT_PARAMETERS, version=DEFAULT_PROMPT_VERSION)
render_user_message(description, version=DEFAULT_PROMPT_VERSION)
render_estimation_prompt(request, version=DEFAULT_PROMPT_VERSION) -> (system, user)
load_examples(version=DEFAULT_PROMPT_VERSION)
```

System templates receive `use_examples` and the three parameter values; user templates receive the three parameter values and `description`; a template uses what it needs. `v1` templates name the text `transcription`, so the loader also passes the description as `transcription`: the only concession to the old version, documented in the loader. `StrictUndefined` still catches a variable that is really missing.

### Service

`generate_estimation(description, settings, *, ..., parameters=DEFAULT_PROMPT_PARAMETERS)` and `stream_estimation()` take the parameters; `build_system_prompt(use_examples, parameters)` stays `lru_cache`d (6 × 3 × 3 × 2 = 108 variants at most). `_call_kwargs()` and the cache key use it, so the parameters reach the provider and the key without new code in the key itself. OpenAI's `prompt_cache_key` gets the parameters in its value, so each variant routes to its own prompt cache.

`EstimationResult` gains `prompt_version` and `parameters` (`PromptParameters`); `EstimationResponse.from_result()` returns `prompt_version`, `project_type`, `detail_level` and `output_format`. On a cache hit they come from the request (the key already guarantees they match).

The first argument and every internal name move from `transcription` to `description` (`description_chars` in `CallInfo` and the logs), so the code reads like the contract.

### When the evaluation runs

`evaluate_estimation()` checks the seven-section format with the task table. It runs when `evaluate` is true **and** the output format is `phases_table` **and** the detail level is `medium` or `detailed`. Otherwise `validation` is `null` and the service logs `estimation_evaluation_skipped` with `output_format` and `detail_level`. A `line_items`, `narrative` or `summary` output would otherwise get failing checks for following the instructions it was given. Structured output (live session) will replace the text evaluator; extending it now would be throwaway work.

### Config and context endpoints

- `GET /api/v1/config` adds `prompt_version` (the default version) and `parameters`: for each of the three, its `values` (in enum order) and its `default` (from `DEFAULT_PROMPT_PARAMETERS`). The chat builds its selectors from it and stays a pure API client.
- `GET /api/v1/context` accepts `project_type`, `detail_level` and `output_format` as optional query parameters (defaults from `DEFAULT_PROMPT_PARAMETERS`, invalid values 422) and returns the two system prompts for them, plus `prompt_version` and the parameters used. The examples are those of the default version.

### Chat

The "Opciones" section gets three selectors with Spanish labels ("Tipo de proyecto", "Nivel de detalle", "Formato de salida") and Spanish option names mapped in `streamlit_app.py` (values from `/config`, defaults selected). The chat sends them with every message and asks `/context` for the prompt of the current selection. The 422 warning reads the error on `description`. `metrics_from_response()` stores the parameters and the prompt version for the reports. The input stays `st.chat_input` until the next change.

### Reports

The per-estimation report shows the three parameters (Spanish labels) and the prompt version next to the provider, model and options. The comparison table gets one "Parámetros" column (type · detail · format). File names do not change.

### Samples and CI

Each `transcripciones/*.json` file holds `description` and the three parameters chosen for its content (`tienda-vinos`: `ecommerce`; `curso-landing`, `inyeccion`: `website`; `reunion-corta-portal-saas`, `reunion-larga-restaurantes`: `web_saas`; the invalid ones keep an invalid `description`), all with `detailed` and `phases_table` so the CI live check keeps its evaluation score. `scripts/check_live_estimation.py` reads `description` from the request file.

## Risks / Trade-offs

- [Breaking change for API clients] → there are no external clients; every client in the repo moves in this change. The 422 names the missing fields.
- [The examples use the full format; a `summary` or `narrative` request may copy their table] → the `v2` intro says to follow the requested format and detail over the examples' layout. Checked on real outputs during apply (`tienda-vinos.json`, `claude-haiku-4-5`): `phases_table`/`detailed`, `line_items`/`medium` and `narrative`/`summary` each followed its format and section list, but `medium` kept 3 to 5 items per list instead of at most three, anchored by the examples even after a stricter wording. Accepted for now; structured output (live session) is the real fix.
- [More prompt variants dilute the providers' prompt cache] → each variant is cached on its own; acceptable for a course project. `use_examples` already doubled the variants.
- [`DEFAULT_PROMPT_PARAMETERS` looks like an API default] → the API has no default; the constant is documented as the default for `/context`, `/config` suggestions and internal callers only.
- [Evaluation coverage drops for non-table formats] → logged as skipped; covered later by structured output.
- [Cache entries made with `v1` become unreachable] → expected: they expire with their TTL.

## Migration Plan

Deploy as one commit: API, chat, samples and CI move together. Old cache entries expire on their own. Rollback is reverting the commit (`v1` still exists, so the old default can be restored by reverting `DEFAULT_PROMPT_VERSION`).

## Open Questions

None.
