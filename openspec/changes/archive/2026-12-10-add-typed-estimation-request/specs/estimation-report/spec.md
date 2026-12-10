# Spec

## MODIFIED Requirements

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
