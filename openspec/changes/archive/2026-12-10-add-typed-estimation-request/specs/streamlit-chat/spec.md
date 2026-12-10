# Spec

## MODIFIED Requirements

### Requirement: Input validated before any LLM call

The API SHALL validate each message: at least 50 characters after trimming surrounding whitespace and at most 50,000. The chat SHALL NOT validate the text itself. It sends every message as the request's `description` and turns the API's 422 for `description` into an assistant warning that explains the limit, with the message's length.

An invalid message SHALL NOT cause any LLM call, and it is not an error: the reply is a warning, as before.

#### Scenario: Too short

- **WHEN** the user submits a message shorter than 50 characters after trimming
- **THEN** the API answers 422, the assistant reply says the transcription must be at least 50 characters, and no LLM call is made

#### Scenario: Too long

- **WHEN** the user submits a message longer than 50,000 characters
- **THEN** the API answers 422, the assistant reply states the maximum length, and no LLM call is made

#### Scenario: No local check

- **WHEN** `streamlit_app.py` is read
- **THEN** it does not validate the text with `EstimationRequest`

### Requirement: CAG context sidebar

The app SHALL show a sidebar (`st.sidebar`) on every run, with these read-only sections below the metrics and options sections, filled from `GET /api/v1/context` with the prompt parameters currently selected (see "Estimation options"):

- **System prompt**: the text of `system_prompts.with_examples` or `system_prompts.without_examples`, following the `use_examples` option currently selected, for the selected prompt parameters: the prompt the next message will send. It is shown in a read-only code block, with its length in characters.
- **CAG context**: every entry of `examples`, in order, each in its own expander showing its `meeting_summary` and its `estimation` (rendered as Markdown), with the number of examples in the section heading. When `use_examples` is off, the section SHALL say that the examples are not sent with the current options.

The configured provider and model are shown in the options section. The sidebar SHALL NOT make any LLM call, and SHALL NOT show any API key. When the context cannot be loaded, both sections SHALL say so.

#### Scenario: Sidebar on first load

- **WHEN** the app is loaded with the API running and no conversation
- **THEN** the sidebar shows the configured provider and model in the options section, a code block whose text equals the API's `build_system_prompt()` for the default parameters, and one expander per example of `load_examples()`

#### Scenario: Prompt without examples

- **WHEN** the user turns off the examples option
- **THEN** the code block's text equals `build_system_prompt(use_examples=False)`, and the CAG context section says the examples are not sent

#### Scenario: Examples shown in full

- **WHEN** the expander of an example is opened
- **THEN** it shows that example's `meeting_summary` and its `estimation`

#### Scenario: Context unavailable

- **WHEN** the app is loaded and the API cannot be reached
- **THEN** the system prompt and CAG context sections say they could not be loaded, and the page renders

#### Scenario: Prompt follows the parameters

- **WHEN** the user selects `narrative` as the output format
- **THEN** the code block's text equals the API's system prompt for the selected parameters with `output_format` `narrative`

### Requirement: Estimation options

The sidebar SHALL have an "Opciones" section, right below the metrics section, with the three prompt parameters and the five request options the API accepts. Its data comes from `GET /api/v1/config`:

- **Tipo de proyecto**, **Nivel de detalle** and **Formato de salida**: one selector per prompt parameter, listing `parameters.<name>.values` with Spanish option names, the `default` selected. Every message sends the selected values.
- **Provider**: a selector listing `providers` (the providers with an API key on the API), the configured provider first and selected by default. A caption SHALL say that only providers with a key configured on the API are listed. The chat does not name key variables, since `/config` never returns them.
- **Model**: a selector listing the selected provider's `models`, its default model first, selected by default. It SHALL reset to that default when the selected provider changes.
- **Use examples** (`use_examples`): a toggle, on by default.
- **Evaluate** (`evaluate`): a toggle, on by default.
- **Use cache** (`use_cache`): a toggle, on by default. When `cache_enabled` is false, it SHALL be shown disabled with a caption saying how to turn the cache on (`REDIS_URL` on the API).

A caption SHALL show the configured provider and model (`provider`, `model`). The selected values SHALL be kept in `st.session_state` across reruns. When `/config` cannot be loaded (API unreachable or misconfigured), the section SHALL show the warning in place of the parameter, provider and model selectors, and the toggles SHALL still be shown.

#### Scenario: Defaults

- **WHEN** the API runs with `LLM_PROVIDER=anthropic`, only `ANTHROPIC_API_KEY` set and no `LLM_MODEL`
- **THEN** the provider selector offers only `anthropic`, the model selector offers the Anthropic catalog models with `claude-haiku-4-5` selected, the parameter selectors show their defaults (web SaaS, detailed, phases table), and the toggles are on

#### Scenario: Both providers available

- **WHEN** the API runs with `LLM_PROVIDER=anthropic` and both API keys set
- **THEN** the provider selector offers `anthropic` then `openai`, with `anthropic` selected

#### Scenario: Provider changed

- **WHEN** both API keys are set and the user selects `openai` after having selected `claude-haiku-5-5`
- **THEN** the model selector offers only the OpenAI catalog models, with `gpt-4o-mini` selected

#### Scenario: Cache switch without a cache

- **WHEN** the API runs with `REDIS_URL` empty
- **THEN** the "Usar caché" toggle is disabled and a caption says to set `REDIS_URL` to turn the cache on

#### Scenario: Cache bypassed from the chat

- **WHEN** the cache is available, a transcription has been estimated, the user turns "Usar caché" off and sends it again
- **THEN** the LLM is called, the reply's status is `bypass`, and the next identical message with the toggle on is a hit with the new estimation

#### Scenario: Options unavailable

- **WHEN** the app is loaded and `/config` cannot be loaded
- **THEN** the options section shows the warning, no key value appears, and the toggles are shown

#### Scenario: Parameters sent

- **WHEN** the user selects "Tienda online", "Resumen" and "Narrativo" and sends a message
- **THEN** the request has `project_type` `ecommerce`, `detail_level` `summary` and `output_format` `narrative`
