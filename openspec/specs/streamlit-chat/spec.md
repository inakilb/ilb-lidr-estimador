# Spec

## Purpose

Defines the Streamlit interface (`streamlit_app.py`, session 3; an estimation form since session 4), a client of the API only (`api_client.py`): how it is started next to the API, the estimation form (description, prompt parameters, "Estimar" and "Ver prompt"), one estimation per submission with the results kept in the browser session, newest first, streamed from `POST /api/v1/estimate/stream` with interrupted turns marked, the sidebar with the latest estimation's metrics (from the `done` event), the request options (provider, model, examples, evaluation, cache, from `GET /api/v1/config`), cached and fallback answers marked as such, the session section (comparison report download, clear history) and the CAG context (system prompt, examples, from `GET /api/v1/context`), the per-estimation report download, validation by the API's 422, configuration with `ESTIMATOR_API_BASE_URL` and no API key, behaviour when the API is unavailable, and how errors are shown without leaking secrets or the transcription.

## Requirements

### Requirement: Chat application entry point

The repository root SHALL contain `streamlit_app.py`, a Streamlit application started with `streamlit run streamlit_app.py` (or `uv run streamlit run streamlit_app.py`) from the repository root, with the API running (`uv run uvicorn app.main:app`). It SHALL show a page title, a short description of what to paste and choose, the estimation form (see "Estimation form") and, below it, the results of the session. `streamlit_app.py` SHALL NOT import `app.services`, `app.config` or `app.model_catalog`. It reaches the service only through the API, with `api_client`.

#### Scenario: App opens the form

- **WHEN** the API is running and `uv run streamlit run streamlit_app.py` is started from the repository root
- **THEN** the browser page shows the title, the description and the estimation form, with no results yet

#### Scenario: App loads without the API

- **WHEN** the app is loaded and the API is not running
- **THEN** the page still renders without an exception

#### Scenario: No service imports

- **WHEN** `streamlit_app.py` is read
- **THEN** it imports nothing from `app.services`, `app.config` or `app.model_catalog`, and importing its modules in a fresh interpreter loads neither `app.services` nor LiteLLM

### Requirement: Estimation form

The page SHALL take its input from an `st.form` at the top of the page (session 4), not from `st.chat_input`. The form SHALL contain:

- a text area **"Descripción del proyecto"**, for the meeting transcription or a summary;
- one selector per prompt parameter, **"Tipo de proyecto"**, **"Nivel de detalle"** and **"Formato de salida"**, listing `parameters.<name>.values` from `GET /api/v1/config` with Spanish option names and the `default` selected;
- a selector **"Versión del prompt"**, listing `prompt_versions` from `GET /api/v1/config` with `prompt_version` (the default, `v3`) selected; its value is sent as the `prompt_version` query parameter;
- a submit button **"Estimar"**, which sends one estimation request with the description and the selected parameters;
- a submit button **"Ver prompt"**, which sends nothing and refreshes the sidebar's system prompt for the parameters in the form (see "CAG context sidebar").

The form SHALL NOT clear its fields when submitted, so the same description can be estimated again with other parameters. When `/config` cannot be loaded, the form SHALL show the text area and the buttons without the selectors (the version included), and a request SHALL send the suggested default parameters (`web_saas`, `detailed`, `phases_table`).

#### Scenario: Form on first load

- **WHEN** the app is loaded with the API running
- **THEN** the page shows the form with an empty text area, the three parameter selectors on their defaults (web SaaS, detailed, phases table), the version selector on `v3` and the "Estimar" and "Ver prompt" buttons, and no `st.chat_input`

#### Scenario: Estimate with the selected parameters

- **WHEN** the user writes a description, selects "Tienda online", "Resumen" and "Narrativo" and presses "Estimar"
- **THEN** one request is sent with that `description` and `project_type` `ecommerce`, `detail_level` `summary` and `output_format` `narrative`, and the description is still in the text area afterwards

#### Scenario: Preview the prompt

- **WHEN** the user selects "Narrativo" and presses "Ver prompt"
- **THEN** no estimation request is sent, no result is added, and the sidebar's system prompt is the one for `output_format` `narrative`

#### Scenario: Form without the configuration

- **WHEN** the app is loaded and `/config` cannot be loaded
- **THEN** the form shows the text area and both buttons but no parameter selectors

#### Scenario: Version chosen in the form

- **WHEN** the user selects `v2` as the prompt version and presses "Estimar"
- **THEN** the request is sent with `prompt_version=v2`, and the stored metrics have `prompt_version` `v2`

### Requirement: One transcription, one estimation

Each press of "Estimar" SHALL be treated as one project description (usually a meeting transcription) and SHALL produce exactly one estimation request.

**Request.** The app SHALL send `POST /api/v1/estimate/stream` with the form's description as `description`, the form's three prompt parameters, and the options selected in the sidebar when the form is submitted (`provider`, `model`, `use_examples`, `evaluate`, `use_cache`). The request is therefore the same one `POST /api/v1/estimate` would make: the system prompt is the API's `build_system_prompt(use_examples, parameters)`. Earlier results SHALL NOT be sent.

**Display.** The submitted text SHALL be shown in a user message with a caption of its parameters, and the `token` texts SHALL be streamed into an assistant message below it with `st.write_stream`, so the text appears as the model writes it. When the `done` event arrives, its `estimation` SHALL be stored in the session and rendered as Markdown on later reruns.

**Interruption.** The app SHALL close the HTTP response when the script run ends for any reason, including Streamlit interrupting it because the user submitted the form again or changed a widget. The API then stops the estimation and logs it as cancelled.

#### Scenario: Transcription estimated

- **WHEN** the user submits a valid description with the default parameters and options
- **THEN** the app shows it as a user message, makes one request to the stream endpoint whose LLM call has the system prompt `build_system_prompt()` and only that description as the user message, with the configured provider and model, and shows the returned estimation as an assistant message

#### Scenario: Options applied

- **WHEN** the user selects another catalog model of the provider, turns off the examples and the evaluation, and submits a description
- **THEN** the request carries that model, `use_examples` false and `evaluate` false, the LLM call uses that model and the system prompt `build_system_prompt(use_examples=False)`, and the stored result has no evaluation

#### Scenario: Other provider applied

- **WHEN** both API keys are set on the API, the user selects `openai` and submits a description
- **THEN** the LLM call goes to OpenAI with `gpt-4o-mini`, and the stored metrics have `provider` `openai`

#### Scenario: Answer streamed

- **WHEN** the API sends the estimation in several `token` events
- **THEN** the assistant message is written with `st.write_stream` from those texts, and after the rerun that follows the page shows the complete estimation

#### Scenario: Interrupted by a new submission

- **WHEN** the script run is interrupted while the answer is streaming
- **THEN** the HTTP response is closed before the run ends, and the session stores a note in place of the reply, saying that the estimation was interrupted

#### Scenario: New run drawn before the old one stops

- **WHEN** a new run draws the results while an earlier turn still has no reply (the stopped run, in its own thread, has not recorded anything yet)
- **THEN** that earlier turn is shown with the interruption note, in its place among the results

#### Scenario: Second description is independent

- **WHEN** the user submits a second description after a first estimation
- **THEN** the LLM call for it contains neither the first description nor the first estimation

### Requirement: Conversation kept in the session

The app SHALL keep every submitted turn (the description, the parameters it was sent with, and its reply, including error replies and interruption notes) in `st.session_state`, and SHALL redraw all of them below the form on every rerun of the same browser session, **newest first**. While a new estimation streams, it SHALL appear right below the form, above the earlier results. The turns SHALL NOT be persisted outside the session.

#### Scenario: Several estimations in a row

- **WHEN** the user submits two descriptions one after the other
- **THEN** both results are visible below the form, the second one first

#### Scenario: Parameters shown with each turn

- **WHEN** a turn was sent with `ecommerce`, `summary` and `narrative`, whatever its reply
- **THEN** its user message shows those parameters with their Spanish names

#### Scenario: New session starts empty

- **WHEN** a new browser session opens the app
- **THEN** no result is shown below the form

### Requirement: Input validated before any LLM call

The API SHALL validate each description: at least 50 characters after trimming surrounding whitespace and at most 50,000. The app SHALL NOT validate the text itself. It sends every submitted description as the request's `description`, including an empty one, and turns the API's 422 for `description` into an assistant warning that explains the limit, with the text's length.

An invalid description SHALL NOT cause any LLM call, and it is not an error: the reply is a warning.

#### Scenario: Too short

- **WHEN** the user submits a description shorter than 50 characters after trimming
- **THEN** the API answers 422, the assistant reply says the transcription must be at least 50 characters, and no LLM call is made

#### Scenario: Too long

- **WHEN** the user submits a description longer than 50,000 characters
- **THEN** the API answers 422, the assistant reply states the maximum length, and no LLM call is made

#### Scenario: No local check

- **WHEN** `streamlit_app.py` is read
- **THEN** it does not validate the text with `EstimationRequest`

### Requirement: Configuration from the environment

The app SHALL read its configuration with `api_client.ChatSettings`, from `.env` or the environment:

- `ESTIMATOR_API_BASE_URL`;
- `APP_ENV` and `LOG_LEVEL`, used to configure logging once per process.

The app SHALL NOT read, hold or contain any API key: the keys stay in the API process. An invalid `ESTIMATOR_API_BASE_URL` SHALL be shown as a warning naming the variable, and the page SHALL still render.

#### Scenario: Default base URL

- **WHEN** `ESTIMATOR_API_BASE_URL` is not set
- **THEN** the app calls the API at `http://localhost:8000`

#### Scenario: No key in the source

- **WHEN** `streamlit_app.py` and `api_client.py` are read
- **THEN** they contain no API key value and no API key variable is read

### Requirement: API client

`api_client.py`, at the repository root, SHALL hold the chat's HTTP client and its settings.

**Settings.** `ChatSettings` (pydantic-settings) SHALL read, from `.env` or the environment:

- `ESTIMATOR_API_BASE_URL`: an `http(s)://host[:port]` URL, default `http://localhost:8000`;
- `APP_ENV`;
- `LOG_LEVEL`.

Every other variable SHALL be ignored, so the chat process never holds an API key.

**Client.** `EstimatorClient` SHALL wrap an `httpx.Client` given to it, which tests replace with `TestClient(app)`. It SHALL offer:

- `config()`: `GET /api/v1/config`;
- `context()`: `GET /api/v1/context`;
- `stream_estimation(transcription, options)`: `POST /api/v1/estimate/stream` with the transcription and the options (`provider`, `model`, `use_examples`, `evaluate`, `use_cache`), yielding the text of each `token` event and then exposing the `done` payload as the result.

Behaviour of `stream_estimation()`:

- it SHALL send a new `X-Request-ID` (UUID4) per estimation;
- it SHALL ignore SSE comment lines;
- a non-200 response SHALL raise `ApiError` with the status code, the `detail` (a string, or the validation error list of a 422) and `retryable`, true for 503;
- an `error` event SHALL raise `ApiError` with the event's fields;
- a connection failure or a timeout SHALL raise `ApiUnavailable` naming the base URL;
- closing the stream before it ends SHALL close the HTTP response.

**Timeouts.** 5 s to connect. For reads: 150 s on the stream, above the API's worst case before the first token (retries plus fallback), and 10 s on the GET routes.

#### Scenario: Stream parsed

- **WHEN** the API answers with three `token` events and a `done` event
- **THEN** iterating the stream yields the three texts in order, and its result is the `done` payload

#### Scenario: HTTP error before the stream

- **WHEN** the API answers 503 with a `detail`
- **THEN** `ApiError` is raised with status 503, that detail and `retryable` true, before any text is yielded

#### Scenario: Error event

- **WHEN** the API sends two `token` events and then an `error` event with `reason` `incomplete`
- **THEN** the two texts are yielded and then `ApiError` is raised with the event's status code, detail and reason

#### Scenario: API not running

- **WHEN** nothing listens at `ESTIMATOR_API_BASE_URL`
- **THEN** `ApiUnavailable` is raised, naming the URL

#### Scenario: No keys in the chat's settings

- **WHEN** `.env` holds `ANTHROPIC_API_KEY` and `ESTIMATOR_API_BASE_URL`
- **THEN** `ChatSettings` exposes the base URL and has no field holding the key

### Requirement: API unavailable

When the API cannot be reached, the page SHALL still render: the title, the form and the sidebar. In that case:

- the options section SHALL show a warning naming `ESTIMATOR_API_BASE_URL`'s value and how to start the API (`uv run uvicorn app.main:app`), in place of the provider and model selectors;
- the form SHALL show no parameter selectors (see "Estimation form");
- the system prompt and example sections SHALL say that they could not be loaded;
- a description sent while the API is down SHALL get an error reply with the same explanation, and the form SHALL remain usable.

When the API answers but is misconfigured (500), the options section SHALL show its `detail`, which names the variables at fault and never a value.

#### Scenario: API down on load

- **WHEN** the app is loaded and nothing listens at the base URL
- **THEN** the page renders without an exception, and the sidebar shows the warning with the URL

#### Scenario: Submission while the API is down

- **WHEN** a description is submitted and the API cannot be reached
- **THEN** the assistant reply is an error saying the API is not available at the URL, and the form can be submitted again

#### Scenario: API misconfigured

- **WHEN** the API's settings are invalid (the configured provider's key is missing)
- **THEN** the options section shows a warning naming `ANTHROPIC_API_KEY`, and no key value appears

### Requirement: Errors shown without leaking details

When an estimation fails, the app SHALL show an `st.error` message in the assistant reply, with a short Spanish explanation and the API's `detail`, and the chat SHALL remain usable. This covers:

- an HTTP error before the stream;
- an `error` event partway through it;
- the API being unreachable or timing out.

The explanation SHALL follow the failure:

| Failure | Explanation |
| ------- | ----------- |
| retryable (503, or an `error` event with `retryable` true) | the provider is not available now; try again |
| 502 or a non-retryable upstream `error` event | provider error |
| `reason` `incomplete` | no complete estimation was produced |
| 422 (other than validation) or 501 | unsupported configuration |
| HTTP 500 (the API's configuration is invalid) | the API is misconfigured, with its `detail` (variables named, no values) |
| `reason` `internal` | the estimation could not be generated |
| unreachable or timed out | the API is not available at `ESTIMATOR_API_BASE_URL`, with how to start it |

When the error comes after part of the text was shown, the message SHALL say that the partial text was discarded, and only the error SHALL be stored in the conversation.

The app SHALL NOT show a traceback, and SHALL NOT show or log the transcription text. Each failure SHALL be logged once as `ui_estimation_failed`, with `status_code` (null when unreachable), `reason`, `partial` and the request's `request_id`.

#### Scenario: Upstream error

- **WHEN** the API answers 503 before the stream
- **THEN** the assistant reply is an error message that says to try again, no traceback is shown, and the next transcription can be submitted

#### Scenario: Error partway through the stream

- **WHEN** the stream ends with an `error` event after some text has been shown
- **THEN** the assistant reply shows an error saying that the partial estimation was discarded, and after a rerun only the error remains in that reply

#### Scenario: Incomplete estimation

- **WHEN** the model returns a truncated answer and the API sends an `error` event with `reason` `incomplete`
- **THEN** the assistant reply is an error message explaining that no complete estimation was produced

#### Scenario: Secrets not exposed

- **WHEN** any error is shown
- **THEN** neither an API key nor the transcription text appears in the page or in the chat's log

### Requirement: CAG context sidebar

The app SHALL show a sidebar (`st.sidebar`) on every run, with these read-only sections below the metrics and options sections, filled from `GET /api/v1/context` with the prompt version and parameters of the form's last submission (either button), or the defaults before any submission:

- **System prompt**: the text of `system_prompts.with_examples` or `system_prompts.without_examples`, following the `use_examples` option currently selected, in a read-only code block, with its length in characters and a caption naming the version and the parameters it was built for (Spanish names). Since a form does not rerun the app until it is submitted, the prompt follows the form's parameters after "Estimar" or "Ver prompt", and the examples option live.
- **CAG context**: every entry of `examples` (the examples the prompt sends, which in `v3` depend on the project type), in order, each in its own expander showing its `meeting_summary` and its `estimation` (rendered as Markdown), with the number of examples in the section heading. When `use_examples` is off, the section SHALL say that the examples are not sent with the current options.

The configured provider and model are shown in the options section. The sidebar SHALL NOT make any LLM call, and SHALL NOT show any API key. When the context cannot be loaded, both sections SHALL say so.

#### Scenario: Sidebar on first load

- **WHEN** the app is loaded with the API running and no results
- **THEN** the sidebar shows the configured provider and model in the options section, a code block whose text equals the API's `build_system_prompt()` for the default parameters, and one expander per example `select_examples()` returns for the default version and project type

#### Scenario: Prompt without examples

- **WHEN** the user turns off the examples option
- **THEN** the code block's text equals `build_system_prompt(use_examples=False)` for the form's parameters, and the CAG context section says the examples are not sent

#### Scenario: Examples shown in full

- **WHEN** the expander of an example is opened
- **THEN** it shows that example's `meeting_summary` and its `estimation`

#### Scenario: Context unavailable

- **WHEN** the app is loaded and the API cannot be reached
- **THEN** the system prompt and CAG context sections say they could not be loaded, and the page renders

#### Scenario: Prompt follows the submitted parameters

- **WHEN** the user selects `narrative` as the output format and presses "Ver prompt" or "Estimar"
- **THEN** the code block's text equals the API's system prompt for the form's parameters with `output_format` `narrative`, and its caption names "Narrativo"

#### Scenario: Examples of the selected type

- **WHEN** the user selects "App móvil" and presses "Ver prompt" with `v3`
- **THEN** the CAG context section lists only the `mobile_app` examples, and the prompt caption names `v3`

### Requirement: Last estimation metrics

When a turn produces an estimation, its stored reply SHALL include a summary built from the `done` event's `EstimationResponse`:

- `provider`, `model`;
- the four token counts of `usage`: `input_tokens`, `cache_read_input_tokens`, `cache_creation_input_tokens`, `output_tokens`;
- `estimated_cost_usd`;
- `llm_duration_ms` and `first_token_ms`;
- `use_examples`;
- `evaluate` (whether `validation` is not null);
- `created_at` (the local date and time the message was sent, ISO 8601 with offset);
- when evaluated, `score` and the names of the failed checks (the `validation.checks` entries that are false, in order).

The summary SHALL keep the same keys as before, so the reports and the sidebar read it unchanged. It SHALL NOT include the transcription, the estimation text or any key.

The first sidebar section SHALL show the metrics of the latest turn that produced an estimation:

- provider and model;
- the options it was made with (with or without examples, evaluated or not);
- input tokens, as the total sent (uncached + cache read + cache write), with the parts;
- output tokens;
- response time (`llm_duration_ms`) and time to first token, both in seconds;
- cost in USD;
- evaluation score and the failed checks, when evaluated.

Numbers SHALL use the Spanish format (thousands with a dot, decimals with a comma). The section SHALL be drawn at the end of the run, so it shows the estimation just streamed.

When no turn has produced an estimation, the section SHALL say that no estimation has been made yet. When the latest turn did not produce an estimation (error, invalid input or interruption), it SHALL say so, and keep showing the metrics of the last estimation.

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
- **THEN** its metrics summary contains neither the transcription, nor the estimation text, nor an API key

### Requirement: Estimation options

The sidebar SHALL have an "Opciones" section, right below the metrics section, with the five request options the API accepts besides the prompt parameters (which are in the form, see "Estimation form"). Its data comes from `GET /api/v1/config`:

- **Provider**: a selector listing `providers` (the providers with an API key on the API), the configured provider first and selected by default. A caption SHALL say that only providers with a key configured on the API are listed. The app does not name key variables, since `/config` never returns them.
- **Model**: a selector listing the selected provider's `models`, its default model first, selected by default. It SHALL reset to that default when the selected provider changes.
- **Use examples** (`use_examples`): a toggle, on by default.
- **Evaluate** (`evaluate`): a toggle, on by default.
- **Use cache** (`use_cache`): a toggle, on by default. When `cache_enabled` is false, it SHALL be shown disabled with a caption saying how to turn the cache on (`REDIS_URL` on the API).

A caption SHALL show the configured provider and model (`provider`, `model`). The selected values SHALL be kept in `st.session_state` across reruns. When `/config` cannot be loaded (API unreachable or misconfigured), the section SHALL show the warning in place of the provider and model selectors, and the toggles SHALL still be shown.

#### Scenario: Defaults

- **WHEN** the API runs with `LLM_PROVIDER=anthropic`, only `ANTHROPIC_API_KEY` set and no `LLM_MODEL`
- **THEN** the provider selector offers only `anthropic`, the model selector offers the Anthropic catalog models with `claude-haiku-4-5` selected, the toggles are on, and no prompt parameter selector is in the sidebar

#### Scenario: Both providers available

- **WHEN** the API runs with `LLM_PROVIDER=anthropic` and both API keys set
- **THEN** the provider selector offers `anthropic` then `openai`, with `anthropic` selected

#### Scenario: Provider changed

- **WHEN** both API keys are set and the user selects `openai` after having selected `claude-haiku-5-5`
- **THEN** the model selector offers only the OpenAI catalog models, with `gpt-4o-mini` selected

#### Scenario: Cache switch without a cache

- **WHEN** the API runs with `REDIS_URL` empty
- **THEN** the "Usar caché" toggle is disabled and a caption says to set `REDIS_URL` to turn the cache on

#### Scenario: Cache bypassed from the form

- **WHEN** the cache is available, a description has been estimated, the user turns "Usar caché" off and submits it again
- **THEN** the LLM is called, the reply's status is `bypass`, and the next identical submission with the toggle on is a hit with the new estimation

#### Scenario: Options unavailable

- **WHEN** the app is loaded and `/config` cannot be loaded
- **THEN** the options section shows the warning, no key value appears, and the toggles are shown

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
