# Spec

## Purpose

Defines code quality tooling: ruff as linter and formatter (course settings, default rules, version pinned by `uv.lock`, Python files only), a code base kept lint-clean and formatted without behavior changes, and enforcement of both in CI.

## Requirements

### Requirement: Linter and formatter configured

The project SHALL use ruff as its linter and formatter, declared as a uv development dependency with its version pinned by `uv.lock`, and configured in `pyproject.toml` with `line-length = 100` and `target-version = "py311"`. The lint rules SHALL be ruff's default set, with FastAPI's `Depends` declared as an immutable call for the bugbear rules. ruff SHALL NOT be part of the runtime dependencies (`requirements.txt`, Docker image).

#### Scenario: Runtime dependencies unchanged

- **WHEN** `requirements.txt` is regenerated from `uv.lock` with `--no-dev`
- **THEN** it does not contain ruff, and it is identical to the committed file

#### Scenario: FastAPI dependency pattern accepted

- **WHEN** a route declares a parameter with a default of `Depends(...)`
- **THEN** ruff does not report `B008` for it

### Requirement: Clean code base

`uv run ruff check .` SHALL report no findings, and `uv run ruff format --check .` SHALL report no files to reformat, on the whole repository. Fixing or formatting the code SHALL NOT change its behavior.

#### Scenario: Lint passes

- **WHEN** `uv run ruff check .` runs at the repository root
- **THEN** it exits with status 0 and reports no findings

#### Scenario: Format check passes

- **WHEN** `uv run ruff format --check .` runs at the repository root
- **THEN** it exits with status 0 and reports that all files are already formatted

#### Scenario: Behavior unchanged

- **WHEN** the test suite runs after the lint fixes and the formatting
- **THEN** every test passes, the same as before the change

### Requirement: Code quality enforced in CI

The CI `test` job SHALL run `uv run ruff check .` and `uv run ruff format --check .` after installing the locked dependencies, and any finding or unformatted file SHALL fail the workflow.

#### Scenario: Lint finding fails CI

- **WHEN** a pushed commit contains code that ruff reports, or code that is not formatted
- **THEN** the CI workflow fails at the corresponding ruff step
