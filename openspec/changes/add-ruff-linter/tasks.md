# Tasks

## 1. Setup

- [x] 1.1 Run the test suite and record the baseline (151 passed)
- [x] 1.2 `uv add --dev ruff`, confirm `requirements.txt` is unchanged when regenerated from the lock
- [x] 1.3 Add `[tool.ruff]` (`line-length = 100`, `target-version = "py311"`) and `[tool.ruff.lint.flake8-bugbear] extend-immutable-calls = ["fastapi.Depends"]` to `pyproject.toml`

## 2. Clean the code base

- [x] 2.1 `uv run ruff check . --fix` (safe fixes only), and review the diff
- [x] 2.2 Fix the remaining findings by hand: `check=False` on the two `subprocess.run` calls, drop the `.replace("Z", ...)` before `fromisoformat`; confirm B008 no longer appears
- [x] 2.3 `uv run ruff format .`, and check that no string literal content changed (diff review)
- [x] 2.4 `uv run ruff check .` and `uv run ruff format --check .` both exit 0
- [x] 2.5 Run the test suite: same count as the baseline, all passing

## 3. CI

- [x] 3.1 Add the `Lint (ruff check)` and `Format check (ruff format --check)` steps to the `test` job after `uv sync --locked`
- [x] 3.2 Validate the workflow YAML, and run the two commands locally

## 4. Documentation

- [x] 4.1 README "Tests y CI": `uv run ruff check .` / `uv run ruff format .`, and the new CI steps
- [x] 4.2 CLAUDE.md: ruff commands under Commands, replace "No linter yet", mention the configuration
