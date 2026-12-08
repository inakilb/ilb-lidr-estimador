# Spec

## MODIFIED Requirements

### Requirement: Estimate without examples

With `use_examples` false, the service SHALL send a system prompt that keeps the role, the estimation rules, the Spanish output format, the missing-information policy and the transcription-as-data rule, but contains none of the prompt version's examples (`load_examples()`) and no reference to examples. The response SHALL report `use_examples` false.

#### Scenario: Prompt without examples

- **WHEN** an estimation is requested with `use_examples` false
- **THEN** the system prompt sent to the provider contains no `meeting_summary` or `estimation` returned by `load_examples()`, but still contains the rules and the Spanish headings

#### Scenario: Response reports the option

- **WHEN** the request has `use_examples` false
- **THEN** the response has `use_examples` false
