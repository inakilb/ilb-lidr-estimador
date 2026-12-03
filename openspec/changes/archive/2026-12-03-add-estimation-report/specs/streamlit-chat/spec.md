# Spec

## ADDED Requirements

### Requirement: Estimation options

The sidebar SHALL have an "Opciones" section, right below the metrics section, with the four request options the API accepts:

- **Provider**: a selector listing the providers available to the service (registered, with an API key configured), the configured `LLM_PROVIDER` first and selected by default. Providers without a key SHALL be named in a caption with the variable to set, never with a value.
- **Model**: a selector listing the models of `app.model_catalog.MODELS` whose provider is the selected provider, the provider's default model first: the configured `LLM_MODEL` (also when it is not in the catalog) for the configured provider, the catalog default for the other one. It SHALL default to that model, and SHALL reset to it when the selected provider changes.
- **Use examples** (`use_examples`): a toggle, on by default.
- **Evaluate** (`evaluate`): a toggle, on by default.

The selected values SHALL be kept in `st.session_state` across reruns. When the settings are invalid, the section SHALL show the configuration warning (`describe_config_error()`, no values) in place of the provider and model selectors, and the toggles SHALL still be shown.

#### Scenario: Defaults

- **WHEN** the app is loaded with `LLM_PROVIDER=anthropic`, only `ANTHROPIC_API_KEY` set and no `LLM_MODEL`
- **THEN** the provider selector offers only `anthropic`, a caption says `OPENAI_API_KEY` is needed for `openai`, the model selector offers `claude-haiku-4-5` and `claude-haiku-5-5` with `claude-haiku-4-5` selected, and both toggles are on

#### Scenario: Both providers available

- **WHEN** the app is loaded with `LLM_PROVIDER=anthropic` and both API keys set
- **THEN** the provider selector offers `anthropic` then `openai`, with `anthropic` selected

#### Scenario: Provider changed

- **WHEN** both API keys are set and the user selects `openai` after having selected `claude-haiku-5-5`
- **THEN** the model selector offers only the OpenAI catalog models, with `gpt-4o-mini` selected

#### Scenario: Invalid configuration

- **WHEN** the app is loaded and the key of the configured provider is missing
- **THEN** the options section shows a warning naming the missing variable, no key value appears, and the two toggles are shown

### Requirement: Report downloads

Each assistant reply that holds an estimation SHALL show a download button for its HTML report (`estimation-report` capability), both in the run that streams it and when it is redrawn later. The sidebar SHALL have a "Sesión" section with a download button for the session comparison report of every estimation in the conversation; the button SHALL be disabled when the conversation has no estimation. The download buttons SHALL NOT rerun the script when clicked. Reports SHALL be built in memory for the browser download only; the app SHALL NOT write them to disk or store them outside the browser session.

#### Scenario: Per-estimation button

- **WHEN** an estimation finishes streaming
- **THEN** its assistant message shows a download button whose file name follows the report naming rule, and the button is still there after the next rerun

#### Scenario: No button for failed turns

- **WHEN** a turn ends with an error, an invalid-input warning or the interruption note
- **THEN** that turn has no download button

#### Scenario: Comparison button

- **WHEN** the conversation has two estimations and one failed turn
- **THEN** the "Sesión" section's download button is enabled and its file is the comparison report of the two estimations

#### Scenario: Nothing to compare

- **WHEN** the conversation has no estimation
- **THEN** the comparison download button is disabled

### Requirement: Clear history

The "Sesión" section SHALL have a "Limpiar historial" button that empties the conversation stored in `st.session_state`. After it, the chat, the metrics section and the comparison report SHALL be back to their empty state. The selected options SHALL be kept. Clearing SHALL make no LLM call.

#### Scenario: History cleared

- **WHEN** the conversation has estimations and the user presses "Limpiar historial"
- **THEN** no turn is shown, the metrics section says no estimation has been made yet, the comparison button is disabled, and the options keep their values

## MODIFIED Requirements

### Requirement: One transcription, one estimation

Each message the user submits SHALL be treated as one meeting transcription and SHALL produce exactly one estimation. The app SHALL call `stream_estimation()` from `app.services.llm_service` with that text only and with the options selected in the sidebar when the message is sent (`provider`, `model`, `use_examples`, `evaluate`), so the request is the same one `POST /api/v1/estimate` sends with those options: the system prompt is `build_system_prompt(use_examples)`, the expert estimator role plus, with examples on, every `ESTIMATION_EXAMPLES` entry. Earlier messages of the conversation SHALL NOT be sent to the LLM. The estimation SHALL be streamed into an assistant message with `st.write_stream`, so the text appears as the model writes it. When the stream ends, the final estimation text (`stream.result.estimation`) SHALL be stored in the conversation and rendered as Markdown on later reruns. The app SHALL close the stream when the script run ends for any reason, including Streamlit interrupting it because the user sent a new message or changed a widget, so an abandoned estimation stops at once and is logged as cancelled.

#### Scenario: Transcription estimated

- **WHEN** the user submits a valid transcription with the default options
- **THEN** the app shows it as a user message, makes one LLM call whose system prompt equals `build_system_prompt()` and whose user message contains only that transcription, with the configured provider and model, and shows the returned estimation as an assistant message

#### Scenario: Options applied

- **WHEN** the user selects another catalog model of the provider, turns off the examples and the evaluation, and submits a transcription
- **THEN** the LLM call uses that model and the system prompt `build_system_prompt(use_examples=False)`, and the stored result has no evaluation

#### Scenario: Other provider applied

- **WHEN** both API keys are set, the user selects `openai` and submits a transcription
- **THEN** the LLM call goes to OpenAI with `gpt-4o-mini`, and the stored metrics have `provider` `openai`

#### Scenario: Answer streamed

- **WHEN** the provider sends the estimation in several deltas
- **THEN** the assistant message is written with `st.write_stream` from those deltas, and after the rerun that follows the conversation shows the complete estimation

#### Scenario: Interrupted by a new message

- **WHEN** the script run is interrupted while the answer is streaming
- **THEN** the stream is closed before the run ends, `estimation_cancelled` is logged, and the conversation stores a note in place of the reply, saying that the estimation was interrupted

#### Scenario: New run drawn before the old one stops

- **WHEN** a new run draws the conversation while an earlier turn still has no reply (the stopped run, in its own thread, has not recorded anything yet)
- **THEN** that earlier turn is shown with the interruption note, in its place in the conversation, followed by the new transcription

#### Scenario: Second transcription is independent

- **WHEN** the user submits a second transcription after a first estimation
- **THEN** the LLM call for it contains neither the first transcription nor the first estimation

### Requirement: CAG context sidebar

The app SHALL show a sidebar (`st.sidebar`) on every run, with these read-only sections below the metrics and options sections:

- **System prompt**: the exact text of `build_system_prompt(use_examples)` for the `use_examples` option currently selected, the prompt the next message will send, in a read-only code block, with its length in characters.
- **CAG context**: every entry of `ESTIMATION_EXAMPLES`, in order, each in its own expander showing its `meeting_summary` and its `estimation` (rendered as Markdown), with the number of examples in the section heading. When `use_examples` is off, the section SHALL say that the examples are not sent with the current options.

The configured provider and model are shown in the options section. The sidebar SHALL NOT make any LLM call, and SHALL NOT show any API key.

#### Scenario: Sidebar on first load

- **WHEN** the app is loaded with a valid configuration and no conversation
- **THEN** the sidebar shows the configured provider and model in the options section, a code block whose text equals `build_system_prompt()`, and one expander per `ESTIMATION_EXAMPLES` entry

#### Scenario: Prompt without examples

- **WHEN** the user turns off the examples option
- **THEN** the code block's text equals `build_system_prompt(use_examples=False)`, and the CAG context section says the examples are not sent

#### Scenario: Examples shown in full

- **WHEN** the expander of an example is opened
- **THEN** it shows that example's `meeting_summary` and its `estimation`

#### Scenario: Invalid configuration

- **WHEN** the app is loaded and the key of the configured provider is missing
- **THEN** the system prompt and the examples are still shown, and no key value appears

### Requirement: Last estimation metrics

When a turn produces an estimation, its stored reply SHALL include a summary of the `EstimationResult`: `provider`, `model`, `input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `output_tokens`, `estimated_cost_usd`, `llm_duration_ms`, `first_token_ms`, `use_examples`, `evaluate`, `created_at` (the local date and time the message was sent, ISO 8601 with offset), and, when evaluated, `score` and the names of the failed checks. The summary SHALL NOT include the transcription, the estimation text or any key.

The first sidebar section SHALL show the metrics of the latest turn that produced an estimation:

- provider and model;
- the options it was made with (with or without examples, evaluated or not);
- input tokens, as the total sent (uncached + cache read + cache write), with the parts;
- output tokens;
- response time (`llm_duration_ms`) and time to first token, both in seconds;
- cost in USD;
- evaluation score and the failed checks, when evaluated.

Numbers SHALL use the Spanish format (thousands with a dot, decimals with a comma). The section SHALL be drawn at the end of the run, so it shows the estimation just streamed. When no turn has produced an estimation, it SHALL say that no estimation has been made yet. When the latest turn did not produce an estimation (error, invalid input or interruption), it SHALL say so, and keep showing the metrics of the last estimation.

#### Scenario: Metrics after an estimation

- **WHEN** an estimation finishes with 111 uncached, 6,736 cache-read and 0 cache-write input tokens, 850 output tokens, a cost of 0.0129 USD and a response time of 8,776 ms
- **THEN** the metrics section shows the model, the options, 6.847 input tokens with the parts, 850 output tokens, 8,8 s, the cost and the score, in the same run that streamed it

#### Scenario: Not evaluated

- **WHEN** an estimation is made with the evaluation off
- **THEN** its summary has `evaluate` false and no score, and the metrics section says it was not evaluated

#### Scenario: Latest estimation wins

- **WHEN** two transcriptions are estimated one after the other
- **THEN** the metrics are those of the second estimation

#### Scenario: No estimation yet

- **WHEN** the app is loaded with no conversation
- **THEN** the metrics section says that no estimation has been made yet

#### Scenario: Latest turn failed

- **WHEN** an estimation succeeds and the next transcription fails with an upstream error
- **THEN** the metrics section says the last call did not produce an estimation and still shows the metrics of the first one

#### Scenario: Nothing secret in the summary

- **WHEN** a successful turn's stored reply is inspected
- **THEN** its metrics summary contains neither the transcription, nor the estimation text, nor the API key
