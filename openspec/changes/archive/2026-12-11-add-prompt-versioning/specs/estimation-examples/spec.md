# Spec

## ADDED Requirements

### Requirement: Version v3 examples by project type

The examples of prompt version `v3` SHALL be labelled with their `project_type` and SHALL include at least three examples of each `ProjectType` value (`mobile_app`, `web_saas`, `internal_tool`, `data_pipeline`, `website`, `ecommerce`). They SHALL contain the 7 examples of `v1`, with their text unchanged and their type added, plus new examples for the types that need them. Every `v3` example SHALL follow the requirements of this capability that `v1`'s follow: English, fictitious clients, the seven sections, arithmetic consistency and a duration consistent with the effort.

#### Scenario: Three per type

- **WHEN** `load_examples("v3")` is grouped by `project_type`
- **THEN** every `ProjectType` value has at least three examples

#### Scenario: Existing examples kept

- **WHEN** the `v1` examples are compared with the `v3` examples of the same summary
- **THEN** all 7 are in `v3` with the same `meeting_summary` and `estimation`

#### Scenario: Same rules for every version

- **WHEN** the structure, arithmetic and duration checks run on the examples of `v1`, `v2` and `v3`
- **THEN** every example passes them

## MODIFIED Requirements

### Requirement: Dataset shape

The examples of each prompt version SHALL live in that version's `app/prompts/estimation/<version>/examples.j2`, as plain text (see `prompt-templates`), and SHALL be read with `load_examples(version)`, which returns a list of `EstimationExample` (`app/schemas/prompts.py`). Each entry SHALL have the non-empty string fields `meeting_summary` (what the client asked for in the meeting) and `estimation` (the resulting estimation in Markdown), and a `project_type` (set in `v3`, `None` in `v1` and `v2`). No Python module SHALL hold the examples. Each prompt version owns its copy (`v2` starts with the same examples as `v1`; `v3` adds types and new examples).

#### Scenario: Every entry has both fields

- **WHEN** `load_examples("v1")` is called
- **THEN** every entry has non-empty `meeting_summary` and `estimation`, and no `project_type`

#### Scenario: Examples only in the template

- **WHEN** the `app/` package is searched
- **THEN** the examples' text appears only in the `examples.j2` of the prompt versions (`app/prompts/estimation/<version>/examples.j2`), and `app/context/` does not exist
