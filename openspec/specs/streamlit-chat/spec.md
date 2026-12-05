# Spec

## Purpose

Defines the Streamlit chat interface (`streamlit_app.py`, session 3): how it is started, the one-transcription-one-estimation conversation kept in the browser session, with the answer streamed and interrupted turns marked, the sidebar with the latest estimation's metrics, the request options (provider, model, examples, evaluation, cache), cached answers marked as such, the session section (comparison report download, clear history) and the CAG context (system prompt, examples), the per-estimation report download, input validation with the endpoint's limits, reuse of the LLM service and its CAG system prompt, configuration from `.env`, and how errors are shown without leaking secrets or the transcription.

## Requirements

### Requirement: Chat application entry point

The repository root SHALL contain `streamlit_app.py`, a Streamlit application started with `streamlit run streamlit_app.py` (or `uv run streamlit run streamlit_app.py`) from the repository root. It SHALL show a page title and a short description of what to paste, and a chat interface built with `st.chat_message` and `st.chat_input`.

#### Scenario: App opens a chat

- **WHEN** `uv run streamlit run streamlit_app.py` is started from the repository root with a valid configuration
- **THEN** the browser page shows the title, the description and an empty chat with an input box

#### Scenario: App loads without a configuration

- **WHEN** the app is loaded with no `.env` and no API key
- **THEN** the page still renders without an exception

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

### Requirement: Conversation kept in the session

The app SHALL keep the conversation (each user message and its assistant reply, including error replies) in `st.session_state` and SHALL redraw the whole conversation, in order, on every rerun of the same browser session. The conversation SHALL NOT be persisted outside the session.

#### Scenario: Several estimations in a row

- **WHEN** the user submits two transcriptions one after the other
- **THEN** both user messages and both estimations are visible, in the order they were made

#### Scenario: New session starts empty

- **WHEN** a new browser session opens the app
- **THEN** the chat is empty

### Requirement: Input validated before any LLM call

The app SHALL validate each message with the endpoint's request schema (`EstimationRequest`): at least 50 characters after trimming surrounding whitespace and at most 50,000. An invalid message SHALL get an assistant reply that explains the limit, and SHALL NOT cause any LLM call.

#### Scenario: Too short

- **WHEN** the user submits a message shorter than 50 characters after trimming
- **THEN** the assistant reply says the transcription must be at least 50 characters and no LLM call is made

#### Scenario: Too long

- **WHEN** the user submits a message longer than 50,000 characters
- **THEN** the assistant reply states the maximum length and no LLM call is made

### Requirement: Configuration from the environment

The app SHALL read its configuration, API keys included, through `app.config.get_settings()`, that is from `.env` or the environment, and SHALL NOT contain any API key. When the configuration is invalid (for example the key of the configured provider is missing), the app SHALL show the problem with `st.error`, naming only the fields at fault (`describe_config_error`), and SHALL NOT call the LLM. The app SHALL configure logging with the settings' `APP_ENV` and `LOG_LEVEL` once per process.

#### Scenario: Missing API key

- **WHEN** a transcription is submitted while `LLM_PROVIDER=anthropic` and `ANTHROPIC_API_KEY` is not set
- **THEN** an error message names `ANTHROPIC_API_KEY` as required and no LLM call is made

#### Scenario: No key in the source

- **WHEN** `streamlit_app.py` is read
- **THEN** it contains no API key value

### Requirement: Errors shown without leaking details

When the LLM service raises an error (`LLMUpstreamError`, `IncompleteEstimationError`, `UnsupportedProviderError`, `UnsupportedModelError`), whether before the stream starts or partway through it, the app SHALL show an `st.error` message in the assistant reply, with a short Spanish explanation and the service's error message, and the chat SHALL remain usable. A retryable upstream error SHALL say that the user can try again. When the error comes after part of the text was shown, the error message SHALL say that the partial text was discarded, and only the error SHALL be stored in the conversation. The app SHALL NOT show a traceback, and SHALL NOT show or log the API key or the transcription text.

#### Scenario: Upstream error

- **WHEN** the LLM call fails with an upstream error
- **THEN** the assistant reply is an error message, no traceback is shown, and the next transcription can be submitted

#### Scenario: Error partway through the stream

- **WHEN** the stream fails after some text has been shown
- **THEN** the assistant reply shows an error saying that the partial estimation was discarded, and after a rerun only the error remains in that reply

#### Scenario: Incomplete estimation

- **WHEN** the model returns a truncated or refused answer
- **THEN** the assistant reply is an error message explaining that no complete estimation was produced

#### Scenario: Secrets not exposed

- **WHEN** any error is shown
- **THEN** neither the API key nor the transcription text appears in the page or in the log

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

### Requirement: Estimation options

The sidebar SHALL have an "Opciones" section, right below the metrics section, with the five request options the API accepts:

- **Provider**: a selector listing the providers available to the service (registered, with an API key configured), the configured `LLM_PROVIDER` first and selected by default. Providers without a key SHALL be named in a caption with the variable to set, never with a value.
- **Model**: a selector listing the models of `app.model_catalog.MODELS` whose provider is the selected provider, the provider's default model first: the configured `LLM_MODEL` (also when it is not in the catalog) for the configured provider, the catalog default for the other one. It SHALL default to that model, and SHALL reset to it when the selected provider changes.
- **Use examples** (`use_examples`): a toggle, on by default.
- **Evaluate** (`evaluate`): a toggle, on by default.
- **Use cache** (`use_cache`): a toggle, on by default; when the cache is disabled (`REDIS_URL` empty) it SHALL be shown disabled with a caption saying how to turn the cache on.

The selected values SHALL be kept in `st.session_state` across reruns. When the settings are invalid, the section SHALL show the configuration warning (`describe_config_error()`, no values) in place of the provider and model selectors, and the toggles SHALL still be shown.

#### Scenario: Defaults

- **WHEN** the app is loaded with `LLM_PROVIDER=anthropic`, only `ANTHROPIC_API_KEY` set and no `LLM_MODEL`
- **THEN** the provider selector offers only `anthropic`, a caption says `OPENAI_API_KEY` is needed for `openai`, the model selector offers `claude-haiku-4-5` and `claude-haiku-5-5` with `claude-haiku-4-5` selected, and the toggles are on

#### Scenario: Both providers available

- **WHEN** the app is loaded with `LLM_PROVIDER=anthropic` and both API keys set
- **THEN** the provider selector offers `anthropic` then `openai`, with `anthropic` selected

#### Scenario: Provider changed

- **WHEN** both API keys are set and the user selects `openai` after having selected `claude-haiku-5-5`
- **THEN** the model selector offers only the OpenAI catalog models, with `gpt-4o-mini` selected

#### Scenario: Cache switch without a cache

- **WHEN** the app is loaded with `REDIS_URL` empty
- **THEN** the "Usar caché" toggle is disabled and a caption says to set `REDIS_URL` to turn the cache on

#### Scenario: Cache bypassed from the chat

- **WHEN** the cache is available, a transcription has been estimated, the user turns "Usar caché" off and sends it again
- **THEN** the LLM is called, the reply's status is `bypass`, and the next identical message with the toggle on is a hit with the new estimation

#### Scenario: Invalid configuration

- **WHEN** the app is loaded and the key of the configured provider is missing
- **THEN** the options section shows a warning naming the missing variable, no key value appears, and the toggles are shown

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

### Requirement: Cached answers in the chat

An estimation served from the response cache SHALL be shown like any other, with a caption under it saying it comes from the cache and when it was stored. The metrics section SHALL show:

- for a hit: input and output tokens 0, cost "0 $", response time "—", plus a caption with the saved cost and the original date;
- for a miss or bypass: the real figures, as today, with the prompt cache visible in the input breakdown;
- in every case: a caption with the response cache status (hit, miss, bypass, disabled or unavailable, in Spanish).

The stored metrics summary SHALL gain `cache_status` and, on a hit, `cached_at` and `saved_cost_usd`.

#### Scenario: Second identical message

- **WHEN** the cache is available and the same transcription is sent twice with the same options
- **THEN** the second reply carries the "desde caché" caption, makes no LLM call, and the metrics show cost 0 and the saved cost

#### Scenario: Cache down

- **WHEN** `REDIS_URL` is set but Redis is not running or refuses the credentials
- **THEN** the estimation works, and the metrics say the cache is unavailable

### Requirement: Fallback shown in the chat

**Under the answer:** an estimation answered by a fallback provider SHALL show a caption with:

- the provider and model that answered;
- the requested provider and model;
- the reason, in Spanish (for example "Respondida por openai · gpt-4o-mini: anthropic · claude-haiku-4-5 no respondió (error del servidor o sobrecarga)").

**Metrics:** the metrics section SHALL show the same note, and its figures (tokens, cost, time) SHALL be those of the fallback call. The stored metrics summary SHALL gain `fallback_from_provider`, `fallback_from_model` and `fallback_reason` (null when no fallback was used).

**Options:** the options section SHALL show the fallback order for the selected provider ("Respaldo: openai · gpt-4o-mini", with several providers joined by "→" in the configured order), or say that none is configured and that `LLM_PROVIDERS` sets it.

#### Scenario: Answer from the fallback

- **WHEN** `LLM_PROVIDERS=anthropic,openai`, the requested provider fails with a 529 and OpenAI answers
- **THEN** the reply carries the fallback caption, and the metrics show the fallback's provider, model, tokens and cost and the note

#### Scenario: Fallback configuration visible

- **WHEN** the app is loaded with `LLM_PROVIDERS=anthropic,openai`
- **THEN** with `anthropic` selected the options section shows "Respaldo: openai · gpt-4o-mini", and with `openai` selected "Respaldo: anthropic · claude-haiku-4-5"; without `LLM_PROVIDERS`, a caption mentions it
