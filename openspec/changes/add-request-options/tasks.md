# Tasks

## 1. Service

- [ ] 1.1 Split `INSTRUCTIONS` into an opening line (with or without examples) and the shared blocks; `build_system_prompt(use_examples=True)`, cached per argument
- [ ] 1.2 Per-variant OpenAI `prompt_cache_key`, and the `use_examples` flag passed to both provider functions
- [ ] 1.3 `UnsupportedModelError` and `_resolve_settings(settings, model)`: catalog and provider check (message lists the allowed models), `model_copy(update={"llm_model": model})`, before any client is created
- [ ] 1.4 `generate_estimation(..., *, use_examples=True, evaluate=True, model=None)`; `EstimationResult.use_examples`; `_build_result(..., evaluate)` sets `evaluation` or `None`; remove the `__post_init__` auto-fill; log the options

## 2. API

- [ ] 2.1 `EstimationRequest`: `use_examples`, `evaluate`, `model` (trimmed, max 100 characters, empty means not set), with descriptions and examples
- [ ] 2.2 `EstimationResponse`: `use_examples`; `validation` optional (`null` when not evaluated); `from_result()` updated
- [ ] 2.3 Router: pass the three options to the service; `_to_http_exception` maps `UnsupportedModelError` to 422

## 3. Tests

- [ ] 3.1 Service: default call unchanged; the prompt without examples (no example text, rules and Spanish headings kept, deterministic); the cache key per variant on OpenAI; the model override (allowed, other provider, unknown, no LLM call when rejected; the options and prices of the override applied); `evaluate=False` gives `evaluation` `None` and `evaluate_estimation` is not called
- [ ] 3.2 Endpoint: options passed (and their defaults); `use_examples` echoed; `validation` `null` with `evaluate=false`; 422 for a disallowed model; OpenAPI lists the three fields with defaults
- [ ] 3.3 Update the existing tests for the removed auto-fill (fake results) and the new service signature (fake service functions)
- [ ] 3.4 Run `uv run pytest`, `ruff check` and `ruff format --check`: all pass

## 4. Verification

- [ ] 4.1 Live: `tienda-vinos.json` with and without examples (compare tasks, totals and score), one request with `model` `claude-haiku-5-5`, and one with a disallowed model (422, no LLM call); report the tokens, cache and cost
- [ ] 4.2 Check that a request without options produces the same request to the provider as before (same system prompt, model and options)

## 5. Documentation

- [ ] 5.1 README (Spanish): an "Opciones de la petición" section (the three fields, defaults, effects, the uncached prompt without examples, which models are allowed), with curl examples including a with versus without examples comparison
- [ ] 5.2 CLAUDE.md: the request options in the request flow, and a pointer to the future options left out
