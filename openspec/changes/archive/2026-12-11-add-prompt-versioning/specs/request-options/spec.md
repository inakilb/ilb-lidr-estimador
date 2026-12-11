# Spec

## ADDED Requirements

### Requirement: Prompt version per request

`POST /api/v1/estimate` and `POST /api/v1/estimate/stream` SHALL accept an optional query parameter `prompt_version`, documented in the OpenAPI schema: any existing prompt version (`v1`, `v2`, `v3` today), default `DEFAULT_PROMPT_VERSION` (`v3`). An invalid name or a version without a folder SHALL be rejected with 422 naming it, before any LLM call. The request body SHALL NOT change. The service SHALL render that version's prompt, and the response SHALL report it in `prompt_version`. With `v1`, which predates the prompt parameters, the parameters SHALL still be required and echoed, but they do not change the prompt.

#### Scenario: Version chosen

- **WHEN** a request is sent to `POST /api/v1/estimate?prompt_version=v2`
- **THEN** the LLM receives the `v2` system prompt for the request's parameters, and the response has `prompt_version` `v2`

#### Scenario: Default version

- **WHEN** a request is sent without `prompt_version`
- **THEN** the `v3` system prompt is used and the response has `prompt_version` `v3`

#### Scenario: Unknown version

- **WHEN** a request is sent with `prompt_version=v9` or `prompt_version=../v1`
- **THEN** the response is 422 naming the version and no LLM call is made

#### Scenario: Version on the stream route

- **WHEN** a stream is requested with `prompt_version=v1`
- **THEN** the LLM receives the `v1` system prompt and the `done` event has `prompt_version` `v1`
