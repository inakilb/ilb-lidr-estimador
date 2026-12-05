# Tasks

## 1. Dependencies and supply chain

- [x] 1.1 `uv remove anthropic`; `uv add "litellm==1.111.0"`; `[tool.uv] constraint-dependencies` excluding 1.82.7, 1.82.8 and 1.107.0, and `exclude-newer-package = { litellm = "7 days" }`, with a comment explaining why
- [x] 1.2 Export `requirements.txt` with hashes (drop `--no-hashes`); update the CI export check in `.github/workflows/ci.yml` and any test that asserts the command
- [x] 1.3 Check that the relative cooldown keeps `uv lock --check` and `uv sync --locked` stable (simulate with a later `--exclude-newer`); if not, switch to a fixed date and document it
- [x] 1.4 `tests/test_structure.py`: `litellm` pinned with `==` to a version outside the bad list, the constraint and the cooldown present, `anthropic` absent, `openai` declared, `requirements.txt` hashed and without `anthropic`

## 2. LiteLLM call path (`app/services/llm_service.py`)

- [x] 2.1 LiteLLM configuration at import: `LITELLM_LOCAL_MODEL_COST_MAP` set before the import, `suppress_debug_info`, telemetry off, `drop_params` False; the `_completion(**kwargs)` seam
- [x] 2.2 `PROVIDERS` as name → `ProviderInfo(prefix, key_field)`; `_has_api_key` and `available_providers` read it
- [x] 2.3 `_call_kwargs(...)`: model `<prefix>/<model>`, the API key per call, messages (Anthropic system block with `cache_control`, OpenAI plain system string), `max_tokens` / `max_completion_tokens`, `prompt_cache_key`, the catalog options, `timeout=60`, `num_retries=2`, the stream flags
- [x] 2.4 `_outcome(...)`: usage normalisation (subtract the cache read and write from `prompt_tokens`), `finish_reason` and refusal mapping; `CallInfo` from `response.model` and the hidden-params request ID
- [x] 2.5 `_generate(...)` and `_stream(...)` (one generator: deltas, `first_token_ms`, refusal kept out, final usage, missing-usage error, cancellation with `stream.close()` and null usage)
- [x] 2.6 `_upstream_error(e)` for LiteLLM exceptions (table in the design), quota detection kept, `httpx` / `httpx2` transport errors partway, `retry_after` when exposed
- [x] 2.7 Remove the SDK code (`_anthropic_*`, `_openai_*`, SDK clients, `_anthropic_input_usage`); update the module docstring ("to add a provider")

## 3. Logging (`app/logging_config.py`)

- [x] 3.1 Remove `RETRY_LOGGERS`; LiteLLM loggers at WARNING, with their own handlers removed so they render through the shared formatter

## 4. Tests

- [x] 4.1 `tests/helpers.py`: `FakeCompletion`; `anthropic_response`, `openai_response`, `FakeAnthropicStream`, `openai_chunks` / `FakeOpenAIStream` producing LiteLLM shapes (with `prompt_tokens` including the cache tokens, mapped `finish_reason`, hidden request ID); `status_error` building LiteLLM exceptions; `conftest.py` fixtures patching `_completion` and dispatching on the model prefix
- [x] 4.2 Adapt the request-shape assertions to the LiteLLM call (`messages`, prefixed `model`, limit field); keep the behaviour assertions unchanged
- [x] 4.3 New tests: usage normalisation for both providers (cache read and write), request shapes per provider and per catalog option, no sampling parameters, error mapping table (including quota from both providers and a mid-stream transport error), cancelled stream with null usage, no remote price map, LiteLLM loggers in the shared format
- [x] 4.4 Run `uv run pytest`, `uv run ruff check .` and `uv run ruff format --check .`: all pass

## 5. Verification

- [x] 5.1 Live check (about $0.05): Anthropic generate and stream with a prompt cache write then read; OpenAI generate and stream; Haiku 5.5 and GPT-6 Luna once each; compare usage and cost with the catalog; no key in the logs
- [x] 5.2 Build the Docker image (`docker build -t estimador-cag .`), record its size, and check `/health` in the container
- [x] 5.3 You check: the API with `curl` (miss, then cache hit), and the chat (streamed estimation, a stream interrupted by a new message, the metrics and cost as before)

## 6. Documentation

- [x] 6.1 README (Spanish): stack (LiteLLM instead of the SDKs), "Servicio LLM" (one call path, prompt caching kept), dependencies and supply-chain notes (pin, cooldown, hashes), logs (`estimation_cancelled` null usage for both), Docker image size, test count, export command with hashes
- [x] 6.2 CLAUDE.md: commands (export with hashes), dependencies (litellm pinned, no anthropic), the request flow and provider registry, providers paragraph
