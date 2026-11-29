# Spec

## Purpose

Defines the single catalog of supported LLM models (`app/model_catalog.py`): provider, list prices and request options per model, plus each provider's default model and name pattern. It is consistent, and config and the LLM service read from it, so adding a model means adding one entry.

## Requirements

### Requirement: Single model catalog

`app/model_catalog.py` SHALL be the single place that describes the supported LLM models. For each model ID it SHALL record:

- the provider;
- the list prices in USD per million tokens (input, output, cache write, cache read);
- the extra request options sent with that model.

It SHALL also define, for each provider, the default model and the model-name pattern used to detect models of that provider. `app/config.py` and `app/services/llm_service.py` SHALL take this information from the catalog and SHALL NOT keep their own copies.

#### Scenario: One file to add a model

- **WHEN** a new model of an existing provider is added to the catalog with its provider, prices and options
- **THEN** the service sends its options, computes its cost and accepts it as `LLM_MODEL` for that provider, with no other file changed

#### Scenario: No duplicate tables

- **WHEN** `app/config.py` and `app/services/llm_service.py` are read
- **THEN** neither defines a table of models, prices, request options, default models or model patterns

### Requirement: Catalog is consistent

The catalog SHALL be internally consistent:

- each provider's default model is in the catalog and belongs to that provider;
- each model ID matches its own provider's pattern and no other provider's pattern;
- every price is a non-negative number.

The model IDs, prices and options SHALL be the same as before the extraction: `claude-haiku-4-5`, `claude-haiku-5-5`, `gpt-4o-mini` and `gpt-6-luna`.

#### Scenario: Defaults belong to their provider

- **WHEN** the default model of each provider is looked up in the catalog
- **THEN** it exists and its provider matches

#### Scenario: Patterns identify the provider

- **WHEN** each catalog model ID is checked against every provider's pattern
- **THEN** it matches only its own provider's pattern

### Requirement: Behavior unchanged by the extraction

Extracting the catalog SHALL NOT change any behavior defined in `app-config` and `llm-estimation-service`: defaults, validation of a model from the other provider, request options per model, and cost estimates SHALL stay the same.

#### Scenario: Existing tests unchanged

- **WHEN** the existing config and LLM service tests run after the extraction
- **THEN** they all pass without changes to their assertions
