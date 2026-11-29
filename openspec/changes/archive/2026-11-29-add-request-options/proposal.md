# Proposal

## Why

The course's `session_2_live` branch turns prompt and model decisions into request parameters, so variants can be compared live from Swagger without touching code or `.env`. Our service can only be changed through configuration and a restart. This is the sixth and last improvement from the branch comparison. The user chose three parameters for now: `use_examples`, `evaluate` and `model`. The rest (`num_examples`, `max_tokens`, `thinking_budget`, `preprocessing`, `example_format`) are left for a later change.

## What Changes

- **Three optional fields in `EstimationRequest`.** All default to the current behavior, so existing clients are unaffected.
  - `use_examples` (boolean, default `true`). With `false`, the system prompt keeps the role, the rules and the output format, but **leaves out the 7 examples**. This shows the effect of the CAG context directly, the comparison step 7 made with a scratch script.
  - `evaluate` (boolean, default `true`). With `false`, the service skips the automatic evaluation, and the response's `validation` is `null`.
  - `model` (string, optional). It overrides `LLM_MODEL` for this request. It must be a model in `app/model_catalog.py` that belongs to the configured provider (`LLM_PROVIDER`): for example `claude-haiku-5-5` while on Anthropic, or `gpt-6-luna` while on OpenAI. Anything else gets **422**, with the allowed models in the message.
- **The service takes the options** (`generate_estimation(transcription, settings, *, use_examples, evaluate, model)`). The router just passes them through and stays thin. A disallowed model raises a new `UnsupportedModelError`, which the router maps to 422.
- **The prompt without examples** is a second deterministic variant of the system prompt. Its opening sentence doesn't mention the examples. It's shorter than Haiku 4.5's 4,096-token caching minimum, so Anthropic doesn't cache it: that's expected and harmless. On OpenAI it uses its own `prompt_cache_key`, so it doesn't share a cache key with the full prompt.
- **The response says which options were used:** a new field, `use_examples` (boolean). `model` already reports the model actually used, and `validation` is `null` when `evaluate` is `false`. The log line records the options.
- **Docs:** the README explains the three options and their effect, with curl examples, including a with-examples versus without-examples comparison.

## Capabilities

### New Capabilities

- `request-options`: the optional per-request parameters (`use_examples`, `evaluate`, `model`), their validation and effects.

### Modified Capabilities

- `llm-estimation-service`: "System prompt content" (prompt without examples), "Prompt caching" (the variant without examples isn't required to reach the caching minimum, and it uses its own cache key), and "Estimation result" (the model is the effective one; `evaluation` is absent when `evaluate` is `false`).
- `estimate-endpoint`: "Request schema" (three optional fields), "Response schema" (the `use_examples` field, and `validation` can be `null`), and "Error mapping" (`UnsupportedModelError` → 422).

## Impact

- Changed: `app/schemas/estimation.py`, `app/services/llm_service.py`, `app/routers/estimations.py` (passes the options and maps one more error), tests, README.md, CLAUDE.md.
- No new dependencies and no configuration changes. Requests without the new fields behave exactly as now.
- Requests with `use_examples=false` cost slightly more per input token, because nothing is cached, but they have far fewer tokens: about 900 instead of about 6,700.
