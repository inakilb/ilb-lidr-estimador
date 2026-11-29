# Proposal

## Why

The course branches (`session_2` and `session_2_live`) configure ruff in `pyproject.toml` (`line-length = 100`, `target-version = "py311"`). Our project has no linter or formatter, which `CLAUDE.md` notes and the user asked to be reminded about after step 8. Without one, style drifts, unused imports and small bugs go unnoticed, and nothing checks code quality in CI. This is the second improvement from the branch comparison.

## What Changes

- **Add ruff as a uv dev dependency.** `uv.lock` pins the exact version (currently 0.17.6), so local runs and CI use the same rules. `requirements.txt` and the Docker image stay runtime-only.
- **Configure ruff in `pyproject.toml` with the course's settings:**
  - `line-length = 100`, `target-version = "py311"`;
  - **ruff's default rule set, with no custom `select`**, as in the course. In ruff 0.17 the defaults are broad: pyflakes, import sorting, pyupgrade, bugbear, simplify, RUF, and parts of pylint and refurb;
  - **one adjustment:** FastAPI's `Depends(...)` is declared as an immutable call for bugbear, so the standard FastAPI dependency pattern isn't flagged (`B008`).
- **Clean the existing code:**
  - fix the 24 current findings: 20 automatic fixes and 4 by hand (explicit `check=False` on two `subprocess.run` calls, a redundant `.replace("Z", ...)` before `fromisoformat`, and the `B008`, solved by the configuration above);
  - apply `ruff format` to the whole code base (14 files change), so the formatter check starts green.
- **Enforce in CI:** `uv run ruff check .` and `uv run ruff format --check .` run in the `test` job, before the tests.
- **Docs:** README ("Tests y CI" section) and `CLAUDE.md` get the ruff commands, and `CLAUDE.md` drops "No linter yet".

## Capabilities

### New Capabilities

- `code-quality`: the linter and formatter configuration, the clean state of the code base, and its enforcement in CI.

### Modified Capabilities

<!-- none: ci-pipeline requirements still hold; the ruff steps are covered by the new capability -->

## Impact

- `pyproject.toml` and `uv.lock` (dev dependency and `[tool.ruff]`), `.github/workflows/ci.yml` (two steps), README.md, CLAUDE.md.
- `app/` and `tests/` are reformatted and get the lint fixes. **No behavior changes:** the 151 tests must pass unchanged, before and after.
- The formatting diff is large but mechanical. It goes in the same implementation commit, so later diffs stay clean.
