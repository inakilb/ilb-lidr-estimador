# Spec

## ADDED Requirements

### Requirement: Pinned actions on a supported runtime

Every `uses:` in `.github/workflows/ci.yml` SHALL reference the action by a full 40-character commit SHA, followed on the same line by a comment with the release it corresponds to (`# vX.Y.Z`). When actions are updated, the chosen releases SHALL run on a Node.js runtime that GitHub hasn't deprecated, so runs show no runtime deprecation warnings. A test SHALL enforce the pinning format.

#### Scenario: Action referenced by a tag

- **WHEN** a workflow step uses `actions/checkout@v7` or any reference that isn't a full commit SHA with a version comment
- **THEN** `uv run pytest` fails, naming the line

#### Scenario: Run without runtime deprecation warnings

- **WHEN** the workflow runs on GitHub after the update
- **THEN** no job shows a "Node.js 20 is deprecated" annotation
