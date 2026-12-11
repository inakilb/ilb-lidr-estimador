# Spec

## MODIFIED Requirements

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
