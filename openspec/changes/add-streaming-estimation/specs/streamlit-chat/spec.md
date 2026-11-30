# Spec

## MODIFIED Requirements

### Requirement: One transcription, one estimation

Each message the user submits SHALL be treated as one meeting transcription and SHALL produce exactly one estimation. The app SHALL call `stream_estimation()` from `app.services.llm_service` with that text only, so the system prompt (expert estimator role plus every `ESTIMATION_EXAMPLES` entry) is the same one the `POST /api/v1/estimate` endpoint uses. Earlier messages of the conversation SHALL NOT be sent to the LLM. The estimation SHALL be streamed into an assistant message with `st.write_stream`, so the text appears as the model writes it. When the stream ends, the final estimation text (`stream.result.estimation`) SHALL be stored in the conversation and rendered as Markdown on later reruns. The app SHALL close the stream when the script run ends for any reason, including Streamlit interrupting it because the user sent a new message, so an abandoned estimation stops at once and is logged as cancelled.

#### Scenario: Transcription estimated

- **WHEN** the user submits a valid transcription
- **THEN** the app shows it as a user message, makes one LLM call whose system prompt equals `build_system_prompt()` and whose user message contains only that transcription, and shows the returned estimation as an assistant message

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
