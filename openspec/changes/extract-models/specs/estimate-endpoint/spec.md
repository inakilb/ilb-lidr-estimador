# Spec

## MODIFIED Requirements

### Requirement: Request schema

The request body SHALL be validated by `EstimationRequest`, with a single required field `transcription`:

- surrounding whitespace is trimmed;
- after trimming, values shorter than 50 characters are rejected (as in the course's `session_2` branch), which also covers empty and whitespace-only values;
- values longer than 50,000 characters are rejected;
- unknown fields are ignored.

The schema SHALL include an example transcription for the API documentation, and SHALL declare the minimum and maximum lengths in the OpenAPI schema.

#### Scenario: Missing or empty transcription

- **WHEN** the body is `{}`, `{"transcription": ""}` or `{"transcription": "   "}`
- **THEN** the response is 422 and the LLM service is not called

#### Scenario: Transcription too short

- **WHEN** the transcription has fewer than 50 characters after trimming, even if surrounding whitespace makes the raw value longer
- **THEN** the response is 422 with a message stating the minimum length, and the LLM service is not called

#### Scenario: Minimum length accepted

- **WHEN** the transcription has exactly 50 characters after trimming
- **THEN** the request is accepted and the LLM service receives the trimmed text

#### Scenario: Transcription too long

- **WHEN** the transcription has more than 50,000 characters
- **THEN** the response is 422 and the LLM service is not called

#### Scenario: Whitespace trimmed

- **WHEN** the transcription has leading or trailing whitespace
- **THEN** the LLM service receives it trimmed
