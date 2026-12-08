# Spec

## Purpose

Defines the single catalog of supported LLM models (`app/model_catalog.py`): provider, list prices (with any dated price change) and request options per model, for fifteen models (cheap, mid-range and frontier for Anthropic, OpenAI and Gemini), plus each provider's default model and name pattern. It is consistent, and config and the LLM service read from it, so adding a model means adding one entry.

## Requirements

### Requirement: Single model catalog

`app/model_catalog.py` SHALL be the single place that describes the supported LLM models. For each model ID it SHALL record:

- the provider;
- the list prices in USD per million tokens (input, output, cache write, cache read);
- optionally, dated price changes: the prices that apply from a given date (UTC). The prices in force on a day SHALL be those of the latest change dated on or before it, or the base prices before the first change;
- the extra request options sent with that model.

It SHALL also define, for each provider, the default model and the model-name pattern used to detect models of that provider. `app/config.py` and `app/services/llm_service.py` SHALL take this information from the catalog and SHALL NOT keep their own copies. The cost of a call SHALL be computed with the prices in force on the day of the call.

#### Scenario: One file to add a model

- **WHEN** a new model of an existing provider is added to the catalog with its provider, prices and options
- **THEN** the service sends its options, computes its cost and accepts it as `LLM_MODEL` or in that provider's model list, with no other file changed

#### Scenario: No duplicate tables

- **WHEN** `app/config.py` and `app/services/llm_service.py` are read
- **THEN** neither defines a table of models, prices, request options, default models or model patterns

#### Scenario: Dated price change

- **WHEN** the cost of a `gemini-3.8-flash` call is computed for 2026-12-31 and for 2027-01-01
- **THEN** the first uses $0.75 input / $3.75 output per million tokens and the second $1.50 / $7.50

### Requirement: Catalog is consistent

The catalog SHALL be internally consistent:

- each provider's default model is in the catalog and belongs to that provider;
- each model ID matches its own provider's pattern and no other provider's pattern;
- every price, base or dated, is a non-negative number, and dated changes are in date order.

The catalog SHALL contain these fifteen models, ordered by provider and from cheap to frontier:

- **anthropic** (pattern `^claude-`, default `claude-haiku-4-5`): `claude-haiku-4-5`, `claude-haiku-5-5`, `claude-sonnet-5-5`, `claude-sonnet-5`, `claude-opus-5-5`;
- **openai** (pattern `^(gpt-|o\d)`, default `gpt-4o-mini`): `gpt-4o-mini`, `gpt-6-luna`, `gpt-6.2-sol`, `gpt-6.1-sol`, `gpt-6.2-astra`;
- **gemini** (pattern `^gemini-`, default `gemini-3.5-flash-lite`): `gemini-3.5-flash-lite`, `gemini-3.1-flash-lite`, `gemini-4-hydrogen`, `gemini-3.8-flash`, `gemini-4-carbon`.

The existing four models SHALL keep their IDs, prices and options.

#### Scenario: Defaults belong to their provider

- **WHEN** the default model of each provider is looked up in the catalog
- **THEN** it exists and its provider matches

#### Scenario: Patterns identify the provider

- **WHEN** each catalog model ID is checked against every provider's pattern
- **THEN** it matches only its own provider's pattern

#### Scenario: Five models per provider

- **WHEN** the catalog is read
- **THEN** it has five models for each of `anthropic`, `openai` and `gemini`, in the order above

### Requirement: Behavior unchanged by the extraction

Extracting the catalog SHALL NOT change any behavior defined in `app-config` and `llm-estimation-service`: defaults, validation of a model from the other provider, request options per model, and cost estimates SHALL stay the same.

#### Scenario: Existing tests unchanged

- **WHEN** the existing config and LLM service tests run after the extraction
- **THEN** they all pass without changes to their assertions
