# Spec

## MODIFIED Requirements

### Requirement: Dataset shape

The examples of each prompt version SHALL live in that version's `app/prompts/estimation/<version>/examples.j2`, as plain text (see `prompt-templates`), and SHALL be read with `load_examples(version)`, which returns a list of `EstimationExample` (`app/schemas/prompts.py`). Each entry SHALL have exactly two non-empty string fields: `meeting_summary` (what the client asked for in the meeting) and `estimation` (the resulting estimation in Markdown). No Python module SHALL hold the examples. Each prompt version owns its copy (`v2` starts with the same examples as `v1`).

#### Scenario: Every entry has both fields

- **WHEN** `load_examples("v1")` is called
- **THEN** every entry has exactly the fields `meeting_summary` and `estimation`, both non-empty strings

#### Scenario: Examples only in the template

- **WHEN** the `app/` package is searched
- **THEN** the examples' text appears only in the `examples.j2` of the prompt versions (`app/prompts/estimation/v1/examples.j2` and `app/prompts/estimation/v2/examples.j2`), and `app/context/` does not exist
