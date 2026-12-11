# Spec

## ADDED Requirements

### Requirement: Estimation form

The page SHALL take its input from an `st.form` at the top of the page (session 4), not from `st.chat_input`. The form SHALL contain:

- a text area **"Descripción del proyecto"**, for the meeting transcription or a summary;
- one selector per prompt parameter, **"Tipo de proyecto"**, **"Nivel de detalle"** and **"Formato de salida"**, listing `parameters.<name>.values` from `GET /api/v1/config` with Spanish option names and the `default` selected;
- a submit button **"Estimar"**, which sends one estimation request with the description and the selected parameters;
- a submit button **"Ver prompt"**, which sends nothing and refreshes the sidebar's system prompt for the parameters in the form (see "CAG context sidebar").

The form SHALL NOT clear its fields when submitted, so the same description can be estimated again with other parameters. When `/config` cannot be loaded, the form SHALL show the text area and the buttons without the selectors, and a request SHALL send the suggested default parameters (`web_saas`, `detailed`, `phases_table`).

#### Scenario: Form on first load

- **WHEN** the app is loaded with the API running
- **THEN** the page shows the form with an empty text area, the three selectors on their defaults (web SaaS, detailed, phases table) and the "Estimar" and "Ver prompt" buttons, and no `st.chat_input`

#### Scenario: Estimate with the selected parameters

- **WHEN** the user writes a description, selects "Tienda online", "Resumen" and "Narrativo" and presses "Estimar"
- **THEN** one request is sent with that `description` and `project_type` `ecommerce`, `detail_level` `summary` and `output_format` `narrative`, and the description is still in the text area afterwards

#### Scenario: Preview the prompt

- **WHEN** the user selects "Narrativo" and presses "Ver prompt"
- **THEN** no estimation request is sent, no result is added, and the sidebar's system prompt is the one for `output_format` `narrative`

#### Scenario: Form without the configuration

- **WHEN** the app is loaded and `/config` cannot be loaded
- **THEN** the form shows the text area and both buttons but no parameter selectors

## MODIFIED Requirements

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

### Requirement: CAG context sidebar

The app SHALL show a sidebar (`st.sidebar`) on every run, with these read-only sections below the metrics and options sections, filled from `GET /api/v1/context` with the prompt parameters of the form's last submission (either button), or the default parameters before any submission:

- **System prompt**: the text of `system_prompts.with_examples` or `system_prompts.without_examples`, following the `use_examples` option currently selected, in a read-only code block, with its length in characters and a caption naming the parameters it was built for (Spanish names). Since a form does not rerun the app until it is submitted, the prompt follows the form's parameters after "Estimar" or "Ver prompt", and the examples option live.
- **CAG context**: every entry of `examples`, in order, each in its own expander showing its `meeting_summary` and its `estimation` (rendered as Markdown), with the number of examples in the section heading. When `use_examples` is off, the section SHALL say that the examples are not sent with the current options.

The configured provider and model are shown in the options section. The sidebar SHALL NOT make any LLM call, and SHALL NOT show any API key. When the context cannot be loaded, both sections SHALL say so.

#### Scenario: Sidebar on first load

- **WHEN** the app is loaded with the API running and no results
- **THEN** the sidebar shows the configured provider and model in the options section, a code block whose text equals the API's `build_system_prompt()` for the default parameters, and one expander per example of `load_examples()`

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
