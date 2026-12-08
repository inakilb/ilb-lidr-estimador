# Spec

## MODIFIED Requirements

### Requirement: Context endpoint

`GET /api/v1/context` SHALL return 200 with:

- `system_prompts`: an object with `with_examples` and `without_examples`, exactly the two system prompts `build_system_prompt()` builds;
- `examples`: the examples of the default prompt version (`load_examples()`, see `prompt-templates`), in order, each with `meeting_summary` and `estimation`.

#### Scenario: Prompts match what the LLM receives

- **WHEN** a client requests `GET /api/v1/context`
- **THEN** `system_prompts.with_examples` equals `build_system_prompt(True)` and `system_prompts.without_examples` equals `build_system_prompt(False)`

#### Scenario: Examples listed

- **WHEN** a client requests `GET /api/v1/context`
- **THEN** `examples` has as many entries as `load_examples()`, with the same summaries and estimations, in the same order
