# Spec

## ADDED Requirements

### Requirement: Config router mounted

The application SHALL include the config router (`app/routers/config.py`) with the prefix `/api/v1`, so that `GET /api/v1/config` and `GET /api/v1/context` are served next to the estimation routes. The estimations router SHALL keep serving `POST /api/v1/estimate`, and SHALL also serve `POST /api/v1/estimate/stream`.

#### Scenario: Config routes reachable

- **WHEN** a client requests `GET /api/v1/config` and `GET /api/v1/context` with a valid configuration
- **THEN** both responses are 200, not 404

#### Scenario: Stream route reachable

- **WHEN** a client sends `POST /api/v1/estimate/stream` with an empty body
- **THEN** the response is 422 from the request validation, not 404
