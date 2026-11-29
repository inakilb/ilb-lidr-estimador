# Spec

## MODIFIED Requirements

### Requirement: Estimation result

A successful call SHALL return an `EstimationResult` with:

- `estimation`: the text of the model's response;
- `model`: the configured model ID;
- `provider`;
- token usage: input, output, cache read and cache write tokens;
- `estimated_cost_usd`: the cost computed from the usage at the model's list prices (known for `claude-haiku-4-5`, `claude-haiku-5-5`, `gpt-4o-mini` and `gpt-6-luna`), or `None` when the model has no known price;
- `evaluation`: the result of `evaluate_estimation` on the estimation text, computed by the service for every successful call, with no extra LLM call.

#### Scenario: Successful estimation

- **WHEN** the model finishes normally (`stop_reason` is `end_turn`)
- **THEN** the result has a non-empty `estimation`, `model` `claude-haiku-4-5`, `provider` `anthropic`, the token counts, and a positive `estimated_cost_usd`

#### Scenario: Evaluation attached

- **WHEN** an estimation is generated
- **THEN** the result's `evaluation` is the evaluation of that estimation's text, and the score is logged at INFO level
