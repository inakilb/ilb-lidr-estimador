# Spec

## ADDED Requirements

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
