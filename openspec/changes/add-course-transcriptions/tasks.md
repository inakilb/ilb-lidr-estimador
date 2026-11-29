# Tasks

## 1. Fixtures

- [ ] 1.1 Create `transcripciones/reunion-larga-restaurantes.json` from `session_2_live:estimator/app/fixtures/long_transcription.txt` (text verbatim, line breaks kept, `ensure_ascii=False`, `indent=2`)
- [ ] 1.2 Create `transcripciones/reunion-corta-portal-saas.json` from `short_transcription.txt` (hard line breaks joined into spaces, words unchanged)
- [ ] 1.3 Check both against their sources (exact for the long one, whitespace-normalized for the short one) and against `EstimationRequest`

## 2. Tests

- [ ] 2.1 Add both files to `EXPECTED` in `tests/test_transcripciones.py`; the existing parametrized tests then check that they are valid request bodies accepted by the schema
- [ ] 2.2 Run `uv run pytest`, `ruff check` and `ruff format --check`: all pass

## 3. Live checks

- [ ] 3.1 Start the service and send `reunion-corta-portal-saas.json`: 200, Spanish, the seven sections; record the tokens and cost
- [ ] 3.2 Send `reunion-larga-restaurantes.json`: 200, Spanish, the seven sections; read the estimate in full and check phase-one scope, the budget and how the contradictions were handled; record the tokens, cost and latency
- [ ] 3.3 Stop the server

## 4. Documentation

- [ ] 4.1 README "Pruebas manuales": two new rows (expected results), a note on their origin (course `session_2_live`, English), and a short summary of what the long-meeting run produced
