# Spec

## MODIFIED Requirements

### Requirement: Exact-match cache key

The cache key SHALL be `estimation:v1:` followed by the SHA-256 hex digest of a canonical JSON object (sorted keys) holding everything that changes the request sent to the LLM:

- the system prompt text (so the prompt version, the prompt parameters and the `use_examples` variant);
- the user message (the delimited description);
- the provider;
- the model;
- the model's request options from the catalog;
- `max_tokens`.

The key SHALL NOT depend on `evaluate` or `use_cache`. The `v1` prefix SHALL change when the stored format changes.

#### Scenario: Same request, same key

- **WHEN** two requests have the same description, prompt parameters, provider, model and `use_examples`
- **THEN** they have the same key, whatever their `evaluate` value

#### Scenario: Anything sent to the LLM changes the key

- **WHEN** two requests differ in the description, a prompt parameter, the provider, the model or `use_examples`
- **THEN** their keys differ

#### Scenario: Prompt edits invalidate

- **WHEN** the system prompt text changes (for example, an example estimation is edited)
- **THEN** requests made after the change get keys different from those made before it

#### Scenario: New prompt version invalidates

- **WHEN** a request is made after the default prompt version changed from `v1` to `v2`
- **THEN** its key differs from the key of the same request made with `v1`, so entries stored with `v1` are never served
