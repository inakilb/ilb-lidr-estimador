# Spec

## ADDED Requirements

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

## MODIFIED Requirements

### Requirement: Template layout

The prompts SHALL live in the `app/prompts/` package, separate from the code that uses them: `app/prompts/__init__.py`, `app/prompts/loader.py`, and one folder per use case and version, `app/prompts/<use_case>/<version>/`. The estimation use case SHALL have versions `v1` and `v2`, each with three templates: `system.j2` (role, rules, output format, handling of the transcription), `user.j2` (the block that wraps the transcription) and `examples.j2` (the CAG examples), which `system.j2` SHALL include with `{% include %}`.

#### Scenario: Version files present

- **WHEN** the repository tree is listed
- **THEN** `app/prompts/__init__.py`, `app/prompts/loader.py`, and `system.j2`, `user.j2` and `examples.j2` under both `app/prompts/estimation/v1/` and `app/prompts/estimation/v2/` exist

#### Scenario: Examples included from the system template

- **WHEN** the `system.j2` of `v1` or `v2` is read
- **THEN** it includes `examples.j2` of the same version with `{% include %}`, and does not contain the examples' text itself

### Requirement: Prompt loader

`app/prompts/loader.py` SHALL be the only code that reads the templates. It SHALL render them with a Jinja2 environment that uses `StrictUndefined`, `trim_blocks` and `lstrip_blocks`, and does not autoescape. It SHALL expose:

- `render_system_prompt(use_examples=True, parameters=DEFAULT_PROMPT_PARAMETERS, version=DEFAULT_PROMPT_VERSION) -> str`;
- `render_user_message(description, version=DEFAULT_PROMPT_VERSION) -> str`, which SHALL raise `ValueError` for an empty or whitespace-only description before rendering;
- `render_estimation_prompt(request, version=DEFAULT_PROMPT_VERSION) -> tuple[str, str]`, which takes an `EstimationRequest` and returns `(system, user)` built from its `description`, `use_examples` and three prompt parameters, ready to be sent as separate system and user messages;
- `load_examples(version=DEFAULT_PROMPT_VERSION) -> list[EstimationExample]` (see "Examples kept in the template").

The system templates SHALL receive `use_examples` and the three parameter values; the user templates SHALL receive the three parameter values and `description`, also passed as `transcription`, the name `v1`'s templates use. Rendering SHALL be deterministic: the same arguments give the same text.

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

A prompt version SHALL be named `v` followed by a positive integer (`v1`, `v2`, ...) and SHALL exist as a folder of the use case. The default version SHALL be `v2`, exposed as the constant `DEFAULT_PROMPT_VERSION`; `v1` SHALL stay available and unchanged. Any other name SHALL raise an error that names the version, before any file is read, so a version can never point outside `app/prompts/`. An existing version SHALL never be edited to change behaviour: a new behaviour, including other examples, SHALL go into a new version folder.

#### Scenario: Unknown version

- **WHEN** a prompt or the examples are requested with version `v9` and `app/prompts/estimation/v9/` does not exist
- **THEN** an error naming `v9` is raised

#### Scenario: Invalid version name

- **WHEN** a prompt is rendered with a version such as `../config`, `v1/../v1`, `V1` or `latest`
- **THEN** an error is raised and no file is read
