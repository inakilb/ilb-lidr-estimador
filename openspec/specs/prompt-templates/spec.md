# Spec

## Purpose

Defines the versioned Jinja2 prompt templates of session 4 (`app/prompts/<use_case>/<version>/`) and the loader that renders them (`app/prompts/loader.py`): layout, rendering options, version names, the `v1` snapshots that keep it identical to the previous prompts, version `v2` (the default) that follows the request's prompt parameters, and the CAG examples kept in each version's `examples.j2` and read back with `load_examples()`.

## Requirements

### Requirement: Template layout

The prompts SHALL live in the `app/prompts/` package, separate from the code that uses them: `app/prompts/__init__.py`, `app/prompts/loader.py`, and one folder per use case and version, `app/prompts/<use_case>/<version>/`. The estimation use case SHALL have versions `v1`, `v2` and `v3`, each with three templates: `system.j2` (role, rules, output format, handling of the transcription), `user.j2` (the block that wraps the transcription) and `examples.j2` (the CAG examples), which `v1` and `v2`'s `system.j2` SHALL include whole with `{% include %}`, while `v3`'s renders the examples the loader selects (see "Version v3 selects examples by project type").

#### Scenario: Version files present

- **WHEN** the repository tree is listed
- **THEN** `app/prompts/__init__.py`, `app/prompts/loader.py`, and `system.j2`, `user.j2` and `examples.j2` under `app/prompts/estimation/v1/`, `app/prompts/estimation/v2/` and `app/prompts/estimation/v3/` exist

#### Scenario: Examples included from the system template

- **WHEN** the `system.j2` of `v1` or `v2` is read
- **THEN** it includes `examples.j2` of the same version with `{% include %}`, and does not contain the examples' text itself

### Requirement: Prompt loader

`app/prompts/loader.py` SHALL be the only code that reads the templates. It SHALL render them with a Jinja2 environment that uses `StrictUndefined`, `trim_blocks` and `lstrip_blocks`, and does not autoescape. It SHALL expose:

- `render_system_prompt(use_examples=True, parameters=DEFAULT_PROMPT_PARAMETERS, version=DEFAULT_PROMPT_VERSION) -> str`;
- `render_user_message(description, version=DEFAULT_PROMPT_VERSION, parameters=DEFAULT_PROMPT_PARAMETERS) -> str`, which SHALL raise `ValueError` for an empty or whitespace-only description before rendering;
- `render_estimation_prompt(request, version=DEFAULT_PROMPT_VERSION) -> tuple[str, str]`, which takes an `EstimationRequest` and returns `(system, user)` built from its `description`, `use_examples` and three prompt parameters, ready to be sent as separate system and user messages;
- `load_examples(version=DEFAULT_PROMPT_VERSION) -> list[EstimationExample]` (see "Examples kept in the template");
- `select_examples(version, project_type) -> list[EstimationExample]`: the examples a version's system prompt includes for a project type (all of them for `v1` and `v2`, those of the type for `v3`);
- `available_versions() -> list[str]`: the existing version folders, in numeric order;
- `uses_parameters(version) -> bool`: false for `v1`, which predates the prompt parameters.

The system templates SHALL receive `use_examples`, the three parameter values and `examples` (the selected examples); the user templates SHALL receive the three parameter values and `description`, also passed as `transcription`, the name `v1`'s templates use. Rendering SHALL be deterministic: the same arguments give the same text.

#### Scenario: System and user pair

- **WHEN** `render_estimation_prompt()` is called with an `EstimationRequest` whose `use_examples` is true
- **THEN** it returns a tuple equal to `(render_system_prompt(True, the request's parameters), render_user_message(request.description))`

#### Scenario: Missing variable fails loudly

- **WHEN** a template references a variable that is not passed to it
- **THEN** rendering raises a Jinja2 `UndefinedError` instead of producing an empty value

#### Scenario: Description text is not escaped

- **WHEN** the description contains `<`, `>`, `&` or quotes
- **THEN** the user message contains those characters unchanged

#### Scenario: Empty description rejected

- **WHEN** `render_user_message()` is called with an empty or whitespace-only description
- **THEN** it raises `ValueError` and no template is rendered

#### Scenario: Version v1 still renders

- **WHEN** `render_system_prompt()` and `render_user_message()` are called with `version="v1"`
- **THEN** the results still equal the `v1` snapshots, whatever parameters are passed

### Requirement: Prompt versions

A prompt version SHALL be named `v` followed by a positive integer (`v1`, `v2`, ...) and SHALL exist as a folder of the use case. The default version SHALL be `v3`, exposed as the constant `DEFAULT_PROMPT_VERSION`; `v1` and `v2` SHALL stay available and unchanged, and every existing version SHALL be selectable per request (see `request-options`). Any other name SHALL raise an error that names the version, before any file is read, so a version can never point outside `app/prompts/`. An existing version SHALL never be edited to change behaviour: a new behaviour, including other examples, SHALL go into a new version folder.

#### Scenario: Unknown version

- **WHEN** a prompt or the examples are requested with version `v9` and `app/prompts/estimation/v9/` does not exist
- **THEN** an error naming `v9` is raised

#### Scenario: Invalid version name

- **WHEN** a prompt is rendered with a version such as `../config`, `v1/../v1`, `V1` or `latest`
- **THEN** an error is raised and no file is read

### Requirement: Version v1 matches the previous prompts

The prompts rendered from version `v1` SHALL be byte-for-byte identical to the prompts the service built in Python before the templates existed: the system prompt with examples, the system prompt without examples, and the user message. Snapshots of those three texts SHALL be kept in `tests/fixtures/prompts/v1/` and checked by the tests, so the response cache keys and the providers' prompt caches are not invalidated by the refactor, and any later edit of `v1` is visible as a snapshot change.

#### Scenario: System prompt with examples unchanged

- **WHEN** `render_system_prompt(True, version="v1")` is called
- **THEN** the result equals the snapshot of the system prompt with examples

#### Scenario: System prompt without examples unchanged

- **WHEN** `render_system_prompt(False, version="v1")` is called
- **THEN** the result equals the snapshot of the system prompt without examples, and contains no example and no reference to examples

#### Scenario: User message unchanged

- **WHEN** `render_user_message(..., version="v1")` is called with the snapshot's sample transcription
- **THEN** the result equals the snapshot of the user message

### Requirement: Examples kept in the template

Each version's `examples.j2` SHALL hold that version's CAG examples as plain text, with no Jinja statements or expressions: one `<examples>` block containing, for each example, `<example index="N">` (N from 1, in order), optionally with a `project_type="<type>"` attribute (required in `v3`, absent in `v1` and `v2`), with a `<meeting_summary>` and an `<estimation>` element. The examples SHALL exist only there; no Python module SHALL hold a copy.

`load_examples(version)` SHALL read a version's examples back from its `examples.j2` and return them in order as a list of `EstimationExample`, a frozen data class defined in `app/schemas/prompts.py` with the non-empty strings `meeting_summary` and `estimation` and `project_type` (a `ProjectType`, or `None` when the example has no attribute). It SHALL raise an error when the file does not follow the structure above (an `<example` block that cannot be read, indexes that are not 1, 2, 3, ... in order, or a `project_type` that is not a `ProjectType` value).

#### Scenario: Examples read back

- **WHEN** `load_examples("v1")` is called
- **THEN** it returns 7 `EstimationExample` entries whose summaries and estimations appear, in the same order, in `render_system_prompt(True)`

#### Scenario: Plain text template

- **WHEN** `app/prompts/estimation/v1/examples.j2` is read
- **THEN** it contains no `{{`, `{%` or `{#`

#### Scenario: Malformed examples rejected

- **WHEN** an `examples.j2` contains an `<example` block without an `<estimation>` element, or its indexes skip a number
- **THEN** `load_examples()` raises an error that names the version

#### Scenario: Types read back

- **WHEN** `load_examples("v3")` is called
- **THEN** every entry has a `project_type`, and `load_examples("v1")` entries have none

### Requirement: Version v2 follows the prompt parameters

Prompt version `v2` (`app/prompts/estimation/v2/`) SHALL render the system prompt from the three prompt parameters, in English instructions with a Spanish output, keeping `v1`'s rules, missing-information policy and handling of the user text as data:

- the role SHALL name the project type, as `project_type` with underscores replaced by spaces;
- an `<output_format>` block SHALL contain the requested format's keyword and only its instructions: `phases_table`, the task table `Tarea | Horas | Coste (EUR)` with the rows ordered by delivery phase; `line_items`, the task breakdown as a numbered list with task, role, hours and cost per item; `narrative`, the task breakdown as prose, one paragraph per phase with hours and cost inline, with no table or list in that section;
- a `<detail_level>` block SHALL contain the requested level's instructions: `summary`, only the sections `Desglose de tareas`, `Totales`, `Equipo recomendado` and `Duración estimada`; `medium`, the seven sections with one to three bullets in `Supuestos`, `Fuera de alcance` and `Riesgos`; `detailed`, the seven sections with the assumptions listed per phase and at least three risks, each with its mitigation;
- with examples, an introduction SHALL say that they show the expected rigour, rules and figures, and that the requested format and detail level take precedence over their layout.

`v2/user.j2` SHALL wrap the description in `<project_description>` tags, followed by the closing instruction. `v2/examples.j2` SHALL hold `v2`'s own examples (initially the same as `v1`'s), as plain text.

#### Scenario: Description inside its block

- **WHEN** the `v2` user message is rendered for a description
- **THEN** the description appears verbatim between `<project_description>` and `</project_description>`

#### Scenario: Format keyword only when requested

- **WHEN** the `v2` system prompt is rendered with `output_format` `phases_table`, and again with `narrative`
- **THEN** the first contains `phases_table` and the column list `Tarea | Horas | Coste (EUR)`, and the second contains neither

#### Scenario: Assumptions per phase only when detailed

- **WHEN** the `v2` system prompt is rendered with `detail_level` `detailed`, and again with `summary`
- **THEN** the first contains the instruction to list assumptions per phase, and the second does not, and lists only the four summary sections

#### Scenario: Project type in the role

- **WHEN** the `v2` system prompt is rendered with `project_type` `data_pipeline`
- **THEN** the role mentions `data pipeline` projects

#### Scenario: Every combination renders

- **WHEN** the `v2` system prompt is rendered for every project type, detail level, output format and `use_examples` value
- **THEN** each renders without error and is deterministic

### Requirement: Version v3 selects examples by project type

Prompt version `v3` (`app/prompts/estimation/v3/`) SHALL keep `v2`'s instructions (role with the project type, the `<output_format>` and `<detail_level>` blocks, the examples introduction, `<project_description>`), but its system prompt SHALL include only the examples whose `project_type` is the request's, in the order of `v3/examples.j2`, renumbered from 1, in the same `<example index="N">` markup with `<meeting_summary>` and `<estimation>`. The loader SHALL select them (`select_examples(version, project_type)`) and pass them to `v3/system.j2`, which renders them with a `{% for %}`. Every project type SHALL have at least three examples in `v3` (see `estimation-examples`), so no request gets an empty examples block. Without examples (`use_examples` false), `v3` SHALL send no example and no reference to them.

#### Scenario: Only examples of the requested type

- **WHEN** the `v3` system prompt is rendered for `project_type` `mobile_app` with examples
- **THEN** it contains the `meeting_summary` and `estimation` of every `v3` example labelled `mobile_app`, and of no example with another type

#### Scenario: Renumbered from one

- **WHEN** the `v3` system prompt is rendered for any project type with examples
- **THEN** its examples are numbered `1`, `2`, `3`... in their dataset order

#### Scenario: Every type has examples

- **WHEN** `select_examples("v3", project_type)` is called for every `ProjectType`
- **THEN** each call returns at least three examples

### Requirement: Render log

The loader SHALL log `prompt_rendered` at DEBUG level each time it renders a system or user template, with `version`, `template` (`system.j2` or `user.j2`), `sha256` (the first 16 hexadecimal characters of the SHA-256 of the rendered text), `chars` and, for system templates, `example_count`. It SHALL NOT log the rendered text or the description.

#### Scenario: Render logged

- **WHEN** a `v3` system prompt is rendered for `ecommerce` with examples
- **THEN** one `prompt_rendered` event is logged with `version` `v3`, `template` `system.j2`, a 16-character `sha256` equal to the prefix of the SHA-256 of the returned text, its length and `example_count` 3

#### Scenario: Text never logged

- **WHEN** a user message is rendered for a description
- **THEN** its `prompt_rendered` event contains neither the description nor the rendered text
