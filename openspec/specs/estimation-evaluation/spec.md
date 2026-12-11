# Spec

## Purpose

Defines the automatic evaluation of every generated estimation (`app/services/evaluation.py`): rule checks on the Spanish output with no LLM call, the score and the issues, when it runs (the table format it checks), and verification on real outputs whose slips were first found by hand.

## Requirements

### Requirement: Automatic evaluation without an LLM

`app/services/evaluation.py` SHALL provide `evaluate_estimation(text)`, a pure function that evaluates a generated estimation by parsing its text, with no LLM call and no network access. It SHALL return:

- whether the text is an estimation;
- the result of each check: passed, failed, or not applicable when the part it needs is missing;
- a score: passed checks divided by applicable checks, from 0 to 1, rounded to 3 decimals;
- a list of issues in plain language, one per failed check, with the figures involved.

#### Scenario: No external calls

- **WHEN** `evaluate_estimation` runs on any text
- **THEN** it returns without calling any LLM or network service

#### Scenario: Not an estimation

- **WHEN** the text has neither a `##` title nor a task table (for example "No puedo estimar esto porque no es una solicitud de proyecto de software o web.")
- **THEN** the result has `is_estimation` false, no score, and no checks

### Requirement: Checks against the estimation rules

For a text that is an estimation, the evaluation SHALL run these checks, matching the rules the system prompt imposes:

- `title`: a level-2 title;
- `sections`: the headings `Desglose de tareas`, `Totales`, `Supuestos`, `Fuera de alcance`, `Riesgos`, `Equipo recomendado` and `Duración estimada`, in this order;
- `task_table`: a table with the columns `Tarea`, `Horas` and `Coste (EUR)` and at least one row;
- `row_costs`: every row's cost equals its hours × 62.5;
- `even_hours`: every hour figure in the rows and totals is even;
- `subtotal`: the subtotal's hours and cost equal the sums of the rows;
- `contingency`: the contingency hours are 15% of the subtotal hours rounded to the nearest even number, and its cost equals those hours × 62.5;
- `total`: the total's hours and cost equal subtotal plus contingency;
- `vat_note`: the totals state that the prices exclude VAT;
- `duration`: the stated weeks equal ceil(total hours / (FTE × 30)), and the stated FTE equals the sum of the team's FTE;
- `number_format`: amounts use the Spanish format, with thousands separated by `.` and never by `,`.

Numbers SHALL be read in either format, so an amount written `1,125` is still checked arithmetically, as 1125, and is reported only by `number_format`.

#### Scenario: Well-formed estimation

- **WHEN** an estimation follows every rule
- **THEN** every check passes, the score is 1.0 and there are no issues

#### Scenario: Subtotal does not match the rows

- **WHEN** the rows add up to 444 h but the subtotal states 464 h
- **THEN** `subtotal` fails, and the issue states both figures

#### Scenario: Duration breaks the formula

- **WHEN** the total is 534 h with 3.5 FTE but the duration states 9 weeks
- **THEN** `duration` fails, and the issue states the stated and the expected weeks (6)

#### Scenario: English number format

- **WHEN** row costs are written as `1,125`
- **THEN** `number_format` fails, while `row_costs` and `subtotal` still evaluate those amounts correctly

#### Scenario: Missing part makes dependent checks not applicable

- **WHEN** the estimation has no totals section
- **THEN** `subtotal`, `contingency`, `total` and `vat_note` are failed or not applicable, and the missing section is reported once, not once per dependent check

### Requirement: Verified on real outputs

The repository SHALL contain, under `tests/fixtures/estimations/`, estimations produced by the service in earlier live runs. The tests SHALL assert the exact checks that fail for each one:

- `curso-landing.md` and `tienda-vinos.md`: none (score 1.0);
- `reunion-larga-restaurantes.md`: `subtotal` and `duration`;
- `reunion-corta-portal-saas.md`: `number_format` and `duration`;
- `inyeccion.md`: `duration`;
- `no-es-proyecto.md`: not an estimation.

#### Scenario: Known slips detected

- **WHEN** the evaluation runs on each fixture
- **THEN** the failing checks are exactly the ones listed for that fixture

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
