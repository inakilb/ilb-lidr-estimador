# Tasks

## 1. Evaluation module

- [x] 1.1 Create `app/services/evaluation.py`: `EstimationEvaluation` (frozen dataclass), the ordered check names, and `evaluate_estimation(text)` (detect non-estimation; parse sections, rows, totals, team FTE and duration; read amounts in either format)
- [x] 1.2 Implement the 11 checks, with the not-applicable rules, the score (passed / applicable, 3 decimals) and issues with figures

## 2. Integration

- [x] 2.1 `EstimationResult.evaluation`, set in `_build_result()` for both providers; log the score and failed checks at INFO level
- [x] 2.2 `EstimationValidation` schema and `EstimationResponse.validation`, mapped in `from_result()`; the router stays unchanged

## 3. Tests

- [x] 3.1 Copy the 6 saved live outputs (estimation text only) into `tests/fixtures/estimations/*.md`
- [x] 3.2 `tests/test_evaluation.py`: per-fixture expected failing checks (spec table), a synthetic valid estimation scoring 1.0, one failing case per check, the not-applicable cases (missing totals reported once), the English number format still evaluated arithmetically, and non-estimation text
- [x] 3.3 Update the service and endpoint tests: `evaluation` on the result, `validation` in the response (including a non-estimation answer), and the fake responses in `helpers.py` as needed
- [x] 3.4 Run `uv run pytest`, `ruff check` and `ruff format --check`: all pass

## 4. Verification

- [x] 4.1 Live: one estimation through the running service (`curso-landing.json`); check that `validation` is present, and compare its score and issues with a manual check of that answer
- [x] 4.2 Check that the OpenAPI schema only adds `validation` (and the `EstimationValidation` component)

## 5. Documentation

- [x] 5.1 README (Spanish): the `validation` field in the response example, what each check means, and what the evaluation doesn't do (no quality judgment, no correction)
- [x] 5.2 CLAUDE.md: `app/services/evaluation.py` in the architecture block, and a note on the evaluation in the request flow
