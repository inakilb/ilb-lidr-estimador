# Spec

## ADDED Requirements

### Requirement: Fallback events

Each time the service moves to the next provider, it SHALL log one `llm_fallback` event (WARNING) with:

- `from_provider` and `from_model`: the target that failed;
- `to_provider` and `to_model`: the next provider of the fallback list;
- `reason`: the failure's reason code;
- `upstream_status`;
- `streamed`.

Each failed call SHALL still log its own `llm_request_failed`, before the `llm_fallback` that follows it. `estimation_generated` SHALL gain `fallback_from`: `<provider>/<model>` of the requested target when the fallback answered, null otherwise. A fallback served from the response cache logs `cache_hit` as usual, after `llm_fallback`. No event SHALL contain an API key or the transcription.

#### Scenario: Fallback logged

- **WHEN** a request for Anthropic fails with a 529 and OpenAI answers
- **THEN** the log has, in order:
  - `llm_request_failed` for Anthropic;
  - `llm_fallback` with `from_provider` `anthropic`, `to_provider` `openai` and `reason` `server_error`;
  - `estimation_generated` for OpenAI with `fallback_from` `anthropic/claude-haiku-4-5`

#### Scenario: No fallback, no field value

- **WHEN** the requested provider answers
- **THEN** `estimation_generated` has `fallback_from` null and no `llm_fallback` is logged
