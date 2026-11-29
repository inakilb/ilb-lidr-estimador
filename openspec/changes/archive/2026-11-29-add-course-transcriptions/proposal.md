# Proposal

## Why

Our samples in `transcripciones/` are short (94 to 767 characters) and tidy. Real meeting transcriptions are long, noisy and self-contradictory. The course's `session_2_live` branch ships two fixtures that fill that gap:

- `long_transcription.txt`: a 5,474-word, 32,855-character (33,008-byte) discovery call. A 15-restaurant group wants a custom reservation platform. It includes small talk, a client who changes her mind (SAP integration becomes POS integration; "simple" but also "smart"), a scope split into three phases, a phase-one budget (about €30k, €35k at most) and a September deadline.
- `short_transcription.txt`: a clean, 556-character request for a B2B SaaS admin portal.

This is the fourth improvement from the branch comparison. It gives the service a realistic stress test (does it estimate only phase one, respect the budget, ignore the noise?) and a clean English baseline. Both fixtures are in English, so they also check that the answer comes back in Spanish whatever the input language.

## What Changes

- **Two new request files in `transcripciones/`**, in the same `{"transcription": "..."}` format as the existing samples, so they work with `curl -d @file` and Swagger:
  - `reunion-larga-restaurantes.json`, from `long_transcription.txt`, with the text unchanged;
  - `reunion-corta-portal-saas.json`, from `short_transcription.txt`, with the text unchanged (its hard line breaks joined into normal spaces).
- **Tests:** `tests/test_transcripciones.py` expects the two new files. Both must be valid request bodies accepted by `EstimationRequest` (at least 50 and at most 50,000 characters after trimming).
- **README "Pruebas manuales":** two new rows with the expected results, and a note that they come from the course's `session_2_live` branch and are in English.
- **One live check per file** (about $0.03 in total), recorded in the README: Spanish output, the seven sections, and for the long meeting, phase one only with the budget taken into account.

## Capabilities

### New Capabilities

<!-- none -->

### Modified Capabilities

- `service-verification`: the "Sample transcriptions and manual tests" requirement lists the two new files and their expected results.

## Impact

- New: `transcripciones/reunion-larga-restaurantes.json`, `transcripciones/reunion-corta-portal-saas.json`.
- Changed: `tests/test_transcripciones.py`, README.md.
- No application code changes. The Docker image is unaffected, because `transcripciones/` is in `.dockerignore`.
