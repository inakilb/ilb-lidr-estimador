# Spec

## Purpose

Defines the opt-in provider fallback on the LiteLLM call path: `LLM_PROVIDERS` sets an ordered list of providers, and each request falls back through the other listed providers in that order (the request's own provider removed, each with its default model). It covers the failure reasons that move a request on (rate limits, server errors and overload, timeouts, connection errors, exhausted quota, authentication errors) and those that never do, walking the whole list, streams falling back only before their first text delta, fallback answers cached under the provider that answered, and the `fallback` record that keeps every fallback visible.

## Requirements

### Requirement: Fallback list

When `LLM_PROVIDERS` lists more than one provider (see `app-config`), every estimation request SHALL have a fallback list:

- `LLM_PROVIDERS` with the request's provider removed (the provider it uses: `LLM_PROVIDER`, or the request's `provider` override);
- the configured order kept;
- each entry using that provider's default model: `LLM_MODEL` for the configured provider; for any other, the first entry of its model list (`ANTHROPIC_MODELS`, `OPENAI_MODELS`, `GEMINI_MODELS`), or the catalog default (`DEFAULT_MODELS`) when the list is empty.

The list SHALL apply also when the request overrides `provider` or `model`. Without `LLM_PROVIDERS`, or with a single provider, the list SHALL be empty and no request SHALL fall back.

#### Scenario: Primary first, then the others in order

- **WHEN** `LLM_PROVIDERS=anthropic,openai` and a request with default options fails with a 529
- **THEN** the service calls OpenAI with `gpt-4o-mini`, and the result's `provider` is `openai`

#### Scenario: Request on a later provider

- **WHEN** `LLM_PROVIDERS=anthropic,openai,gemini` and a request with `provider` `openai` fails with a 529
- **THEN** its fallback list is `anthropic` (with `LLM_MODEL`), then `gemini` (with its default model)

#### Scenario: Fallback uses the list's default

- **WHEN** `LLM_PROVIDERS=anthropic,gemini`, `GEMINI_MODELS=gemini-4-hydrogen` and a request on Anthropic fails with a 529
- **THEN** the service falls back to Gemini with `gemini-4-hydrogen`

#### Scenario: Request with its own model

- **WHEN** `LLM_PROVIDERS=anthropic,openai` and a request with `model` `claude-haiku-5-5` fails with a timeout
- **THEN** the service falls back to OpenAI with `gpt-4o-mini`

#### Scenario: No list configured

- **WHEN** `LLM_PROVIDERS` is empty and the provider fails with a 529
- **THEN** the error is reported as before, and no other provider is called

### Requirement: Fallback reasons

`LLMUpstreamError` SHALL carry a `reason` code. The service SHALL move to the next provider only for these reasons, after LiteLLM's own retries:

- `rate_limited` (429);
- `server_error` (5xx, including 529 overloaded);
- `timeout`;
- `connection` (connection refused or lost);
- `quota_exhausted` (no credits);
- `auth_error` (401 or 403).

It SHALL NOT move on for other rejected requests (`rejected`: 400, 404, 422 and other 4xx), for `IncompleteEstimationError` (truncated, refused or empty answers), or for invalid input, an unsupported provider or model, or a provider without a key.

#### Scenario: Eligible failures

- **WHEN** the requested provider fails with each of 429, 500, 529, a timeout, a connection error, an exhausted quota, 401 and 403
- **THEN** each time the next provider is called and its answer is returned

#### Scenario: Not eligible

- **WHEN** the requested provider fails with 400 or 404, or returns a truncated or refused answer
- **THEN** the error is reported, and no other provider is called

### Requirement: Walking the fallback list

A request SHALL try the requested target, then each provider of its fallback list in order, until one answers. It SHALL stop when:

- an attempt fails for a reason that is not eligible: that error is reported;
- the list runs out: the last attempt's error is reported (`LLMUpstreamError` with its `retryable` flag).

Each failed call SHALL log its own `llm_request_failed`, and each move to the next provider one `llm_fallback`. No provider SHALL be tried twice in one request.

#### Scenario: Second provider answers

- **WHEN** the list is `anthropic,openai` and Anthropic fails with a 529
- **THEN** OpenAI answers, and exactly two calls are made

#### Scenario: All fail

- **WHEN** every provider of the list fails with an eligible error
- **THEN** the request fails with the last provider's `LLMUpstreamError`, each provider was called once, and one `llm_request_failed` per provider and one `llm_fallback` per move are logged

#### Scenario: A fallback fails for an ineligible reason

- **WHEN** the requested provider fails with a 529 and the next one returns a 400
- **THEN** the request fails with the 400's error, and no further provider is called

### Requirement: Streaming fallback before the first delta

For `stream_estimation()`, the service SHALL move to the next provider only when the current stream fails before yielding its first text delta, whether it fails while opening or on the first read. The consumer then receives the deltas of the provider that answers, from the start, as one stream. When a stream fails after yielding text, the error SHALL be raised as today, without calling another provider. A stream closed by its consumer SHALL never trigger a fallback.

#### Scenario: Fails before any text

- **WHEN** the requested stream raises a 529 before its first delta
- **THEN** iterating yields the next provider's deltas, and `stream.result` reports that provider and the `fallback` record

#### Scenario: Fails after some text

- **WHEN** the requested stream raises a connection error after two deltas
- **THEN** the two deltas are yielded, then `LLMUpstreamError` is raised, and no other provider is called

### Requirement: Fallback answers in the response cache

Every attempt SHALL use the response cache like any call:

- look up its own key (unless `use_cache` is false);
- after a successful call, store the entry under the key of the provider and model that answered.

The requested target's key SHALL NOT receive a fallback's answer, so the next request tries the requested provider again.

#### Scenario: Stored under the answering provider

- **WHEN** a request for Anthropic falls back to OpenAI with the cache available
- **THEN** the entry is stored under OpenAI's key, Anthropic's key stays empty, and the next identical request calls Anthropic first

#### Scenario: Fallback served from the cache

- **WHEN** the requested provider fails and the next provider's key already has an entry
- **THEN** that entry is served (status `hit`, cost 0), with the `fallback` record

### Requirement: Fallback recorded in the result

A result produced by a fallback SHALL report the provider and model that answered (`provider`, `model`, and the usage and cost of that call). It SHALL carry `fallback` with:

- `requested_provider` and `requested_model`;
- `reason`: the requested target's failure;
- `attempts`: every failed attempt in order, each with `provider`, `model` and `reason`, starting with the requested target.

A result produced by the requested target SHALL have `fallback` `None`.

#### Scenario: Visible fallback

- **WHEN** a request for `anthropic` / `claude-haiku-4-5` is answered by OpenAI after a 529
- **THEN** the result has:
  - `provider` `openai` and `model` `gpt-4o-mini`;
  - `fallback` with `requested_provider` `anthropic`, `requested_model` `claude-haiku-4-5` and `reason` `server_error`;
  - `attempts` holding that one failed attempt
