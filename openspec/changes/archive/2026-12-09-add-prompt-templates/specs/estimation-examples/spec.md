# Spec

## MODIFIED Requirements

### Requirement: Dataset shape

The examples of each prompt version SHALL live in that version's `app/prompts/estimation/<version>/examples.j2`, as plain text (see `prompt-templates`), and SHALL be read with `load_examples(version)`, which returns a list of `EstimationExample` (`app/schemas/prompts.py`). Each entry SHALL have exactly two non-empty string fields: `meeting_summary` (what the client asked for in the meeting) and `estimation` (the resulting estimation in Markdown). No Python module SHALL hold the examples.

#### Scenario: Every entry has both fields

- **WHEN** `load_examples("v1")` is called
- **THEN** every entry has exactly the fields `meeting_summary` and `estimation`, both non-empty strings

#### Scenario: Examples only in the template

- **WHEN** the `app/` package is searched
- **THEN** the examples' text appears only in `app/prompts/estimation/v1/examples.j2`, and `app/context/` does not exist

### Requirement: Size and coverage

The examples of prompt version `v1` SHALL be 7. They SHALL include the three course projects (inventory management platform, real estate landing page with CRM integration, SaaS subscription management MVP) and four WordPress-based projects:

- a corporate website with at least 10 sections;
- a legacy site migration and redesign to WordPress;
- a WooCommerce shop integrated with Correos or a multi-carrier shipping service;
- a WooCommerce shop synchronized with a physical store's POS system.

Both WooCommerce shops SHALL take card payments through the Redsys payment gateway, and their task breakdowns SHALL include a Redsys integration task.

#### Scenario: Count

- **WHEN** `len(load_examples("v1"))` is evaluated
- **THEN** it is 7

#### Scenario: Redsys in the e-commerce examples

- **WHEN** the task tables of the two WooCommerce examples are read
- **THEN** each one contains a task for the Redsys payment gateway integration

#### Scenario: Corporate website section count

- **WHEN** the corporate website example is read
- **THEN** its meeting summary lists at least 10 distinct site sections
