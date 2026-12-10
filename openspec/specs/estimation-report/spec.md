# Spec

## Purpose

Defines the HTML reports of the Streamlit chat (session 3 extra), built by `app/report.py`: the per-estimation report and the session comparison (summary table with a label per distinct transcription, then each estimation), their file names, and the rules that make them safe to open and self-contained (inline CSS, strict Content-Security-Policy, escaped transcription, raw HTML shown as text, safe links only, no images, no key or system prompt). Reports are built in memory and only downloaded by the browser.

## Requirements

### Requirement: Report module

`app/report.py` SHALL build the reports as pure functions, from the data the chat stores for each turn (the transcription, the estimation text and its metrics summary), returning the HTML as a string and the file name. It SHALL make no LLM call, no network call and no file write. It SHALL be imported only by the chat UI, not by the API.

#### Scenario: Built from stored turns

- **WHEN** a report is built from a turn's transcription, estimation and metrics summary
- **THEN** it returns an HTML document and a file name, without calling the LLM or writing any file

### Requirement: Per-estimation report

The per-estimation report SHALL be one self-contained HTML document in Spanish (`lang="es"`) with, in this order:

1. a title and the date and time of the estimation (`created_at`);
2. the provider, the model, the prompt version, the prompt parameters (project type, detail level and output format, with Spanish names) and the options (with or without examples, evaluated or not);
3. the metrics: input tokens as the total with the uncached, cache-read and cache-write parts, output tokens, cost in USD, response time and time to first token in seconds, and, when evaluated, the score and the failed checks;
4. the estimation, rendered from Markdown, tables included;
5. the transcription, inside a collapsed `<details>` element.

Numbers SHALL use the Spanish format. Missing values (no cost for a model outside the catalog, no time to first token) SHALL be shown as "—".

#### Scenario: Content of the report

- **WHEN** the report of an evaluated estimation made with `claude-haiku-4-5` and the examples is built
- **THEN** it shows the date, `anthropic`, `claude-haiku-4-5`, the prompt version, the three parameters, "con ejemplos", the token figures, cost and times in Spanish format, the score, the estimation's Markdown table as an HTML table, and the transcription inside a closed `<details>`

#### Scenario: Not evaluated

- **WHEN** the report of an estimation made with the evaluation off is built
- **THEN** it says the estimation was not evaluated and shows no score

### Requirement: Session comparison report

The comparison report SHALL be one self-contained HTML document in Spanish with:

1. a title, the date and time it was generated, and the number of estimations, plus the number of turns left out because they produced no estimation, when there are any;
2. a summary table with one row per estimation, in conversation order: number, time, a transcription label, provider, model, prompt parameters (project type · detail level · output format), examples (yes/no), evaluated (yes/no), input tokens, output tokens, cost, response time and score. The transcription label SHALL be `T1`, `T2`… assigned by first appearance, and the same transcription text SHALL get the same label, so estimations of the same input can be compared;
3. each estimation as a section with the same content as its per-estimation report, linked from its row in the table.

#### Scenario: Same transcription with different options

- **WHEN** a session has three estimations, the first and the third of the same transcription with and without examples, and the second of another one
- **THEN** the summary table has three rows labelled `T1`, `T2`, `T1`, and shows "sí" and "no" in the examples column for the first and third rows

#### Scenario: Same transcription with two providers

- **WHEN** a session has two estimations of the same transcription, one with `anthropic` and one with `openai`
- **THEN** both rows are labelled `T1`, and the provider column shows `anthropic` and `openai`

#### Scenario: Failed turns left out

- **WHEN** the comparison is built from a session with two estimations and one error turn
- **THEN** it has two rows and says that one turn without an estimation was left out

#### Scenario: Same transcription with different parameters

- **WHEN** a session has two estimations of the same transcription, one with `phases_table` and one with `narrative`
- **THEN** both rows are labelled `T1`, and the parameters column shows each one's output format

### Requirement: Report file names

The per-estimation file name SHALL be `estimacion-<YYYYMMDD-HHMMSS>-<model>-<con|sin>-ejemplos-<evaluada|sin-evaluar>.html`, from the estimation's `created_at`. The comparison file name SHALL be `comparativa-<YYYYMMDD-HHMMSS>-<N>-estimaciones.html`, from the time it is generated. File names SHALL contain only lowercase ASCII letters, digits, dots and hyphens.

#### Scenario: Per-estimation name

- **WHEN** an estimation made at 2026-12-01 15:30:12 with `claude-haiku-4-5`, examples on and evaluation off is named
- **THEN** the file name is `estimacion-20261201-153012-claude-haiku-4-5-con-ejemplos-sin-evaluar.html`

#### Scenario: Comparison name

- **WHEN** a comparison of 3 estimations is generated at 2026-12-01 16:00:00
- **THEN** the file name is `comparativa-20261201-160000-3-estimaciones.html`

### Requirement: Safe, self-contained reports

Reports SHALL be safe to open in a browser and SHALL work offline:

- all CSS inline, no external stylesheet, script, font or image;
- a `Content-Security-Policy` meta element that allows only inline styles (`default-src 'none'; style-src 'unsafe-inline'`), so no script runs and nothing remote loads;
- the transcription SHALL be HTML-escaped plain text;
- raw HTML inside the estimation SHALL be shown as escaped text, never rendered;
- links in the estimation SHALL keep their `href` only for the `http`, `https` and `mailto` schemes; other links SHALL become plain text;
- images in the estimation SHALL be replaced by their alt text;
- no API key, no system prompt, no setting other than provider and model.

#### Scenario: HTML in the transcription

- **WHEN** the transcription contains `<script>alert(1)</script>`
- **THEN** the report contains it as escaped text and no `<script>` element

#### Scenario: HTML and unsafe links in the estimation

- **WHEN** the estimation contains `<img src=x onerror=alert(1)>`, `[clic](javascript:alert(1))` and `![logo](https://example.com/logo.png)`
- **THEN** the report has no `<img>` element, no `javascript:` link and no `onerror` attribute; the raw HTML is shown as text, the link text and the alt text remain

#### Scenario: Policy present

- **WHEN** any report is built
- **THEN** its `<head>` has the Content-Security-Policy meta element and the document references no external URL in a `src` or stylesheet `href`

### Requirement: Cache status in reports

The per-estimation report SHALL show the response cache status among the options, and, for a hit, the saved cost and the original date next to the metrics. The comparison's summary table SHALL have a "Caché" column with the status in Spanish (`acierto`, `fallo`, `forzada`, `desactivada` or `no disponible`), and its cost column SHALL show the cost of that request (0 for a hit). Entries stored before this change, which have no status, SHALL show "—".

#### Scenario: Hit in the comparison

- **WHEN** a session has the same transcription estimated twice, the second time from the cache
- **THEN** both rows are labelled `T1`, the "Caché" column shows `fallo` and `acierto`, and the second row's cost is 0

#### Scenario: Saved cost in the single report

- **WHEN** the report of a cached estimation is built
- **THEN** it shows the "desde caché" status, the saved cost and the original date

### Requirement: Fallback in reports

An estimation answered by a fallback provider SHALL be marked in both reports:

- **The per-estimation report:** a tag with the requested provider and model, and the reason in Spanish.
- **The comparison's summary table:** the provider cell shows the provider that answered followed by "(respaldo)", for example "openai (respaldo)". The row's model, tokens and cost are the fallback call's.

Entries without fallback information SHALL be shown as before.

#### Scenario: Fallback in the comparison

- **WHEN** a session has the same transcription answered once by the requested provider and once by the fallback
- **THEN** both rows are labelled `T1`, and the second row's provider cell reads "openai (respaldo)"

#### Scenario: Fallback tag in the single report

- **WHEN** the report of an estimation answered by the fallback is built
- **THEN** it shows a tag naming the requested provider and model and the reason
