# Spec

## Purpose

Defines the Streamlit chat interface (`streamlit_app.py`, session 3): how it is started, the one-transcription-one-estimation conversation kept in the browser session, input validation with the endpoint's limits, reuse of the LLM service and its CAG system prompt, configuration from `.env`, and how errors are shown without leaking secrets or the transcription.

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

Each message the user submits SHALL be treated as one meeting transcription and SHALL produce exactly one estimation. The app SHALL call `generate_estimation()` from `app.services.llm_service` with that text only, so the system prompt (expert estimator role plus every `ESTIMATION_EXAMPLES` entry) is the same one the `POST /api/v1/estimate` endpoint uses. Earlier messages of the conversation SHALL NOT be sent to the LLM. The estimation SHALL be rendered as Markdown in an assistant message.

#### Scenario: Transcription estimated

- **WHEN** the user submits a valid transcription
- **THEN** the app shows it as a user message, makes one LLM call whose system prompt equals `build_system_prompt()` and whose user message contains only that transcription, and shows the returned estimation as an assistant message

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

When the LLM service raises an error (`LLMUpstreamError`, `IncompleteEstimationError`, `UnsupportedProviderError`, `UnsupportedModelError`), the app SHALL show an `st.error` message in the assistant reply with a short Spanish explanation and the service's error message, and the chat SHALL remain usable. A retryable upstream error SHALL say that the user can try again. The app SHALL NOT show a traceback, and SHALL NOT show or log the API key or the transcription text.

#### Scenario: Upstream error

- **WHEN** the LLM call fails with an upstream error
- **THEN** the assistant reply is an error message, no traceback is shown, and the next transcription can be submitted

#### Scenario: Incomplete estimation

- **WHEN** the model returns a truncated or refused answer
- **THEN** the assistant reply is an error message explaining that no complete estimation was produced

#### Scenario: Secrets not exposed

- **WHEN** any error is shown
- **THEN** neither the API key nor the transcription text appears in the page or in the log
