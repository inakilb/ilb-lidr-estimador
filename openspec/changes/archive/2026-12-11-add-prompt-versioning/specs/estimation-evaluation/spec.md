# Spec

## MODIFIED Requirements

### Requirement: When the evaluation runs

The service SHALL evaluate an estimation only when the request sets `evaluate` true and the prompt produces the seven-section format with the task table that `evaluate_estimation()` checks: with a version that uses the prompt parameters (`v2`, `v3`), when `output_format` is `phases_table` and `detail_level` is `medium` or `detailed`; with `v1`, which ignores them and always asks for that format, always. For any other combination, `evaluation` SHALL be `None` (the response's `validation` `null`) and the service SHALL log `estimation_evaluation_skipped` (INFO) with `output_format` and `detail_level`. A cache hit SHALL follow the same rule.

#### Scenario: Table format evaluated

- **WHEN** an estimation is generated with `output_format` `phases_table`, `detail_level` `detailed` and `evaluate` true
- **THEN** the response has a `validation` object

#### Scenario: Other formats not evaluated

- **WHEN** an estimation is generated with `output_format` `narrative`, or with `detail_level` `summary`, and `evaluate` true
- **THEN** `evaluate_estimation` is not called, the response has `validation` null, and `estimation_evaluation_skipped` is logged

#### Scenario: v1 always evaluated

- **WHEN** an estimation is generated with `prompt_version` `v1`, `output_format` `narrative` and `evaluate` true
- **THEN** the response has a `validation` object
