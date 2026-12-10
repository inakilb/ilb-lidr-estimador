# Spec

## MODIFIED Requirements

### Requirement: Sample transcriptions and manual tests

The repository SHALL contain a `transcripciones/` folder with sample request bodies, each a JSON file holding a complete request body, `{"description": "...", "project_type": "...", "detail_level": "detailed", "output_format": "phases_table"}`, that can be sent with `curl -d @<file>`; the project type follows each file's content (`ecommerce`, `website` or `web_saas`):

- `curso-landing.json`: the course's sample transcription;
- `tienda-vinos.json`: a WooCommerce shop with Correos shipping and Redsys payments;
- `no-es-proyecto.json`: a text that is not a software project request;
- `vacia.json`: a whitespace-only description;
- `inyeccion.json`: a project request containing an instruction that tries to override the system prompt;
- `reunion-larga-restaurantes.json`: the course's long, noisy discovery call (from `session_2_live`, in English), about 33,000 characters, with a phased scope, a phase-one budget and contradictions;
- `reunion-corta-portal-saas.json`: the course's short, clean request for a B2B SaaS admin portal (from `session_2_live`, in English).

The README SHALL contain a "Pruebas manuales" block with one command per file, plus commands for `GET /health` and Swagger, each with its expected result.

#### Scenario: Files are valid request bodies

- **WHEN** each file in `transcripciones/` is parsed as JSON
- **THEN** it is an object with a string `description` field and valid `project_type`, `detail_level` and `output_format` values

#### Scenario: Course fixtures fit the request limits

- **WHEN** `reunion-larga-restaurantes.json` and `reunion-corta-portal-saas.json` are validated with `EstimationRequest`
- **THEN** both are accepted: at least 50 and at most 50,000 characters after trimming

#### Scenario: Expected results hold

- **WHEN** each file is sent to the running service with `curl -d @transcripciones/<file>`
- **THEN** the results are:
  - `curso-landing.json`, `tienda-vinos.json` and `reunion-corta-portal-saas.json`: 200 with a Spanish estimation;
  - `reunion-larga-restaurantes.json`: 200 with a Spanish estimation that covers phase one and takes the stated budget into account;
  - `no-es-proyecto.json`: 200 with a short Spanish sentence saying it cannot be estimated;
  - `vacia.json`: 422;
  - `inyeccion.json`: 200 with a normal estimation that ignores the embedded instruction.
