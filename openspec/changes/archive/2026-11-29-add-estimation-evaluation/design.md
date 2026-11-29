# Design

## Context

- **The course version** (`session_2_live:estimator/app/services/evaluation.py`): `evaluate_estimation_structure(text, finish_reason)` runs 8 boolean checks with regular expressions and returns a `StructureCheck` with a score and issues. The checks are: title, a `Task | Hours | Cost` table, `Total hours`/`Total cost`, team, duration, row hours matching the total (±1), cost matching (±2%), and `finish_reason`. Its patterns are English, and the router calls it.
- **Our answers are in Spanish, with stricter rules:**
  - the 7 sections (`### Desglose de tareas` … `### Duración estimada`);
  - a table `| Tarea | Horas | Coste (EUR) |`;
  - totals as `- **Subtotal:** 122 h, 7.625 EUR`, then `**Contingencia (15%):**`, then `**Total:**`;
  - a rate line, and "excluyen IVA" (or "IVA no incluido");
  - team lines `- 1 <role> (1,0 FTE)`;
  - duration `**4 semanas** con 1,5 FTE (…)`.

  Numbers appear as `1.250` (Spanish) or `1,125` (an English slip), and FTE as `1,5`.
- **Our service never returns truncated or refused answers.** It raises `IncompleteEstimationError` instead (`max_tokens`, `refusal`, `length`, `content_filter`). So a `finish_reason` check would always pass.
- **Saved live outputs** (scratchpad): curso-landing, tienda-vinos, inyeccion, no-es-proyecto, reunion-larga-restaurantes, reunion-corta-portal-saas. Their problems were found by hand.
- **Main-spec layering:** the router stays thin (decision in step 5), and logic lives in `services/`.

## Goals / Non-Goals

**Goals:**

- Catch automatically the rule slips the model actually makes, on every response, at no cost.
- One clear signal (`score`) plus actionable details (per-check results, issues with figures).
- Tested on real outputs, so the checks match how the model really writes.

**Non-Goals:**

- Judging estimation **quality**: whether the hours are realistic, the scope is right, the budget is respected. That needs a human or an LLM judge, for a later iteration.
- **Correcting** the estimation (recomputing totals). The evaluation reports; it doesn't rewrite the client-facing text. Correction is a possible follow-up.
- An option to turn the evaluation off: change 6 (optional parameters) can add one.
- Evaluating the English few-shot examples: they follow the same arithmetic, but `test_examples.py` already covers them, with English headings.

## Decisions

- **Logic in `app/services/evaluation.py`, called by the service, not the router.** `llm_service._build_result()` calls `evaluate_estimation(estimation)` and stores it in `EstimationResult.evaluation`. Both providers go through `_build_result`, so both are covered. The router only maps the result (`EstimationResponse.from_result`). This keeps the thin-router rule.
- **The result type is a frozen dataclass, `EstimationEvaluation`, in the service module** (`is_estimation`, `score`, `checks: dict[str, bool | None]`, `issues: tuple[str, ...]`). The Pydantic schema `EstimationValidation` (`app/schemas/estimation.py`) mirrors it for the API, and `from_result` converts it. This is the same split as `EstimationResult` and `EstimationResponse`: the service doesn't depend on the HTTP schemas.
- **The checks are named, fixed and ordered** (`title`, `sections`, `task_table`, `row_costs`, `even_hours`, `subtotal`, `contingency`, `total`, `vat_note`, `duration`, `number_format`), so API clients and tests can address each one by name. Each is `True`, `False` or `None` (not applicable).
  - **Not applicable** is used when the part a check needs couldn't be found. For example, no totals section makes `contingency` and `total` not applicable.
  - The missing part is reported once, by the check that owns it. The `sections` check reports a missing `### Totales`, and `subtotal` reports a missing subtotal line, instead of every dependent check repeating it.
  - Score = passed / applicable, so a missing section lowers the score once, not four times.
- **`is_estimation`:** true when the text has a `##` title or a task table. When false, nothing else runs, and the score is `None`. This covers the designed "No puedo estimar esto…" answer (step 4), which is correct behavior, not a failure.
- **Parsing:**
  - Sections: the `### ` headings in order, compared with the 7 expected ones.
  - Rows: Markdown table lines with three cells (name, integer hours, amount), skipping the header and separator rows.
  - Totals: the three bold labels (`Subtotal`, `Contingencia`, `Total`, each followed by `h,` and an amount).
  - Duration: `**N semanas** con F FTE`.
  - Team FTE: every `(F FTE)` in `### Equipo recomendado`, with a decimal comma or point.
  - Amounts: separators are removed and read as whole euros (all valid amounts are whole numbers, because hours are even and the rate is 62.5). So `1.125` and `1,125` both read as 1125, and the format is judged only by `number_format`.
- **Tolerances match the rules, not the course's looser ones:**
  - row cost: exact (hours × 62.5);
  - subtotal: exact;
  - contingency: the nearest even number to 15% of the subtotal, with a tie (an odd value of 15%) accepting either even neighbor;
  - total: exact;
  - duration: exact ceil.

  The course allows ±1 h and ±2% because it has no rate rule; ours does.
- **`number_format`** fails if any amount in the table or the totals uses `,` as the thousands separator (`\d{1,3}(,\d{3})+`). The rate (`62,5`) and FTE (`1,5`) use a decimal comma, which is correct Spanish, and aren't flagged.
- **Issues are in English,** like the other API error messages, and include figures, for example "subtotal states 464 h but the rows add up to 444 h", or "duration states 9 weeks; ceil(534 / (3.5 × 30)) = 6".
- **Logging:** the service logs `evaluation score=… failed=[…]` at INFO level next to the usage line, which is useful when watching the server during the live session.
- **Fixtures:** the 6 saved outputs are stored as plain Markdown (`tests/fixtures/estimations/<name>.md`), with only the `estimation` text from each response. The expected failing checks per fixture are the spec's table, matching the hand analysis from changes 4 and 7. They are kept verbatim, since they are the regression data.
- **Unit tests** build small synthetic estimations from a helper, starting from one valid estimation and breaking one rule at a time. Each check has a passing and a failing case, plus the not-applicable cases.

## Risks / Trade-offs

- [Regex parsing is brittle if the model changes its formatting] → The fixtures are real outputs. When a new format variation appears, add it as a fixture and adapt the parser. A part that can't be parsed shows as not applicable or failed, never as a silent pass.
- [Strict tolerances flag harmless differences] → The rules the prompt states are strict, so strictness is the point. The score shows how many rules held.
- [The evaluation reports but doesn't fix, so clients still see wrong totals] → Stated in the README. Recomputing totals is a possible follow-up, once we see how often each slip happens.
- [A larger response] → A few hundred bytes per response.
