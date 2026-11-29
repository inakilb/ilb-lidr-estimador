# Proposal

## Why

The live runs showed that the model breaks its own rules from time to time, even when the answer reads well:

- the long meeting's rows add up to 444 h, but its stated subtotal is 464 h;
- three answers break the duration formula (weeks = ceil(total hours / (FTE × 30)));
- one answer writes thousands in English format (`1,125`).

Today these slips reach the client unnoticed; we found them only by checking by hand. The course's `session_2_live` branch adds an automatic structural evaluation (`evaluation.py`) that scores each answer without an extra LLM call. This is the fifth improvement from the branch comparison. The course version can't be reused as is, because it looks for English headings (`Task | Hours`, `Total hours`) and checks only a few rules. So this change adapts the idea to our Spanish output and our full set of estimation rules.

## What Changes

- **New module `app/services/evaluation.py`.** A pure function `evaluate_estimation(text)`: plain parsing, no LLM call, no network. It checks the estimation against the rules the prompt imposes:
  1. a `##` title;
  2. the seven Spanish sections, in order;
  3. a task table with the `Tarea | Horas | Coste (EUR)` columns and at least one row;
  4. every row's cost equals hours × 62.5 €;
  5. every hour figure is even;
  6. the subtotal (hours and cost) equals the sum of the rows;
  7. the contingency is 15% of the subtotal hours, rounded to the nearest even number, at the same rate;
  8. the total equals subtotal plus contingency;
  9. the totals state that prices exclude VAT;
  10. the duration follows the formula, with the stated FTE equal to the team's FTE;
  11. the numbers use the Spanish format (thousands with `.`, as in `14.375`).

  It returns a score from 0 to 1 (passed checks / applicable checks), each check's result and a list of problems in plain language. A text that isn't an estimation, such as the "No puedo estimar esto…" sentence, is marked `is_estimation: false`, with no score.
- **The service attaches the evaluation to every result.** `EstimationResult` gets an `evaluation` field, so the router stays thin: it receives, delegates and returns. The score is logged at INFO level.
- **The API returns it** in a new response field, `validation` (`EstimationValidation`): `is_estimation`, `score`, `checks` and `issues`. Existing fields don't change.
- **Tests on real outputs.** Six estimations saved from earlier live runs are committed as fixtures in `tests/fixtures/estimations/`. The tests assert exactly the problems found by hand: the clean ones score 1.0; the long meeting fails the subtotal and the duration; the short meeting fails the number format and the duration; `inyeccion` fails the duration; the refusal is not an estimation. Unit tests cover each check with small synthetic texts.
- **Docs:** the README explains the `validation` field and what each check means, in Spanish.

## Capabilities

### New Capabilities

- `estimation-evaluation`: the automatic structural and arithmetic checks of a generated estimation, the score and the issues.

### Modified Capabilities

- `llm-estimation-service`: the "Estimation result" requirement adds the `evaluation` of the generated text.
- `estimate-endpoint`: the "Response schema" requirement adds the `validation` field.

## Impact

- New: `app/services/evaluation.py`, `tests/test_evaluation.py`, `tests/fixtures/estimations/*.md` (6 real outputs).
- Changed: `app/services/llm_service.py` (result field), `app/schemas/estimation.py` (`EstimationValidation`, response field), README.md, CLAUDE.md.
- No new dependencies, no extra LLM calls and no cost. The OpenAPI schema grows by one response field.
