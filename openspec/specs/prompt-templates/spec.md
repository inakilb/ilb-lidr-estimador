# Spec

## Purpose

Defines the versioned Jinja2 prompt templates of session 4 (`app/prompts/<use_case>/<version>/`) and the loader that renders them (`app/prompts/loader.py`): layout, rendering options, version names, the `v1` snapshots that keep it identical to the previous prompts, and the CAG examples kept in `examples.j2` and read back with `load_examples()`.

## Requirements

### Requirement: Template layout

The prompts SHALL live in the `app/prompts/` package, separate from the code that uses them: `app/prompts/__init__.py`, `app/prompts/loader.py`, and one folder per use case and version, `app/prompts/<use_case>/<version>/`. The estimation use case SHALL have version `v1` with three templates: `system.j2` (role, rules, output format, handling of the transcription), `user.j2` (the block that wraps the transcription) and `examples.j2` (the CAG examples), which `system.j2` SHALL include with `{% include %}`.

#### Scenario: Version v1 files present

- **WHEN** the repository tree is listed
- **THEN** `app/prompts/__init__.py`, `app/prompts/loader.py`, `app/prompts/estimation/v1/system.j2`, `app/prompts/estimation/v1/user.j2` and `app/prompts/estimation/v1/examples.j2` exist

#### Scenario: Examples included from the system template

- **WHEN** `app/prompts/estimation/v1/system.j2` is read
- **THEN** it includes `examples.j2` of the same version with `{% include %}`, and does not contain the examples' text itself

### Requirement: Prompt loader

`app/prompts/loader.py` SHALL be the only code that reads the templates. It SHALL render them with a Jinja2 environment that uses `StrictUndefined`, `trim_blocks` and `lstrip_blocks`, and does not autoescape. It SHALL expose:

- `render_system_prompt(use_examples=True, version="v1") -> str`;
- `render_user_message(transcription, version="v1") -> str`, which SHALL raise `ValueError` for an empty or whitespace-only transcription before rendering;
- `render_estimation_prompt(request, version="v1") -> tuple[str, str]`, which takes an `EstimationRequest` and returns `(system, user)` built from its `transcription` and `use_examples`, ready to be sent as separate system and user messages;
- `load_examples(version="v1") -> list[EstimationExample]` (see "Examples kept in the template").

Rendering SHALL be deterministic: the same arguments give the same text.

#### Scenario: System and user pair

- **WHEN** `render_estimation_prompt()` is called with an `EstimationRequest` whose `use_examples` is true
- **THEN** it returns a tuple equal to `(render_system_prompt(True), render_user_message(request.transcription))`

#### Scenario: Missing variable fails loudly

- **WHEN** a template references a variable that is not passed to it
- **THEN** rendering raises a Jinja2 `UndefinedError` instead of producing an empty value

#### Scenario: Transcription text is not escaped

- **WHEN** the transcription contains `<`, `>`, `&` or quotes
- **THEN** the user message contains those characters unchanged

#### Scenario: Empty transcription rejected

- **WHEN** `render_user_message()` is called with an empty or whitespace-only transcription
- **THEN** it raises `ValueError` and no template is rendered

### Requirement: Prompt versions

A prompt version SHALL be named `v` followed by a positive integer (`v1`, `v2`, ...) and SHALL exist as a folder of the use case. The default version SHALL be `v1`, exposed as a constant. Any other name SHALL raise an error that names the version, before any file is read, so a version can never point outside `app/prompts/`. An existing version SHALL never be edited to change behaviour: a new behaviour, including other examples, SHALL go into a new version folder.

#### Scenario: Unknown version

- **WHEN** a prompt or the examples are requested with version `v9` and `app/prompts/estimation/v9/` does not exist
- **THEN** an error naming `v9` is raised

#### Scenario: Invalid version name

- **WHEN** a prompt is rendered with a version such as `../config`, `v1/../v1`, `V1` or `latest`
- **THEN** an error is raised and no file is read

### Requirement: Version v1 matches the previous prompts

The prompts rendered from version `v1` SHALL be byte-for-byte identical to the prompts the service built in Python before the templates existed: the system prompt with examples, the system prompt without examples, and the user message. Snapshots of those three texts SHALL be kept in `tests/fixtures/prompts/v1/` and checked by the tests, so the response cache keys and the providers' prompt caches are not invalidated by the refactor, and any later edit of `v1` is visible as a snapshot change.

#### Scenario: System prompt with examples unchanged

- **WHEN** `render_system_prompt(True)` is called
- **THEN** the result equals the snapshot of the system prompt with examples

#### Scenario: System prompt without examples unchanged

- **WHEN** `render_system_prompt(False)` is called
- **THEN** the result equals the snapshot of the system prompt without examples, and contains no example and no reference to examples

#### Scenario: User message unchanged

- **WHEN** `render_user_message()` is called with the snapshot's sample transcription
- **THEN** the result equals the snapshot of the user message

### Requirement: Examples kept in the template

Each version's `examples.j2` SHALL hold that version's CAG examples as plain text, with no Jinja statements or expressions: one `<examples>` block containing, for each example, `<example index="N">` (N from 1, in order) with a `<meeting_summary>` and an `<estimation>` element. The examples SHALL exist only there; no Python module SHALL hold a copy.

`load_examples(version)` SHALL read a version's examples back from its `examples.j2` and return them in order as a list of `EstimationExample`, a frozen data class defined in `app/schemas/prompts.py` with the non-empty strings `meeting_summary` and `estimation`. It SHALL raise an error when the file does not follow the structure above (an `<example` block that cannot be read, or indexes that are not 1, 2, 3, ... in order).

#### Scenario: Examples read back

- **WHEN** `load_examples("v1")` is called
- **THEN** it returns 7 `EstimationExample` entries whose summaries and estimations appear, in the same order, in `render_system_prompt(True)`

#### Scenario: Plain text template

- **WHEN** `app/prompts/estimation/v1/examples.j2` is read
- **THEN** it contains no `{{`, `{%` or `{#`

#### Scenario: Malformed examples rejected

- **WHEN** an `examples.j2` contains an `<example` block without an `<estimation>` element, or its indexes skip a number
- **THEN** `load_examples()` raises an error that names the version
