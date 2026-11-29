# Design

## Context

Both course branches add `ruff>=0.5` to the dev group and configure only `[tool.ruff] line-length = 100, target-version = "py311"`: no `select`, no CI step, no pre-commit hook.

A trial run with the current ruff (0.17.6) on `app/` and `tests/`, with those settings, gives:

- **Default rules: 24 findings.** I001 ×7, FURB167 ×5, RUF100 ×4, PLR0402 ×3, PLW1510 ×2, UP017 ×1, FURB162 ×1, B008 ×1. Of these, 20 can be fixed automatically.
- **Long lines:** E501 is not in the defaults. Enabling it gives 96 lines over 100 characters, mostly long string literals: error messages, test data, prompt text.
- **Formatting:** `ruff format --check` would reformat 14 of 19 files.

The default rule set has grown a lot since ruff 0.5. In 0.17 it includes F, I, UP, B, SIM, RUF, PLE, PLW, PLR, PLC, FURB, PIE, PT, PYI, ASYNC and more. So the course's "no `select`" now means a fairly strict linter.

The project has a uv `dev` group (`pytest`), CI with a `test` job, and a Docker image built with `--no-dev`.

## Goals / Non-Goals

**Goals:**

- One linter and formatter, matching the course's configuration, with the version pinned by the lock.
- A clean starting point: zero findings and fully formatted, so CI can enforce both from the first commit.
- No behavior changes.

**Non-Goals:**

- Type checking (mypy, pyright): a separate improvement if wanted.
- Pre-commit hooks: not used by the course. The CI step and the documented commands are enough. VS Code's ruff extension picks up `pyproject.toml` automatically for anyone who uses it.
- Enforcing E501 line length (see the decisions).

## Decisions

- **Use ruff's default rule set, without a custom `select`.**
  - Same as the course: anyone comparing branches sees the same configuration.
  - The 0.17 defaults already cover the useful families (bugs, imports, modern syntax, simplifications).
  - Alternative: a curated `select` (e.g. `E, F, I, UP, B, SIM`). Rejected, because it would differ from the course and would be stricter in some places and weaker in others, with no clear gain.
  - The exact rule set is fixed by the version in `uv.lock`, so it cannot change under us: a ruff upgrade is an explicit lock change.
- **Don't enforce E501.** It isn't in the defaults, and `ruff format` already wraps code to 100 columns where it can. The remaining long lines are string literals (prompt text, error messages, test data), which the formatter rightly doesn't split. Splitting them by hand would hurt readability, especially in `examples.py`, whose Markdown must stay exact.
- **`lint.flake8-bugbear.extend-immutable-calls = ["fastapi.Depends"]`** instead of `# noqa: B008` or ignoring B008 everywhere. `Depends()` in a default argument is the documented FastAPI pattern. Declaring it immutable keeps B008 active for real mistakes (for example, a mutable default built by a function call) without per-line exceptions.
- **The manual fixes are explicit, not silenced:**
  - **PLW1510 (`subprocess.run` without `check`):** add `check=False`. Both calls in the tests read `returncode` on purpose: the `git check-ignore` structure test and the import-without-configuration subprocess test.
  - **FURB162:** drop `.replace("Z", "+00:00")` before `datetime.fromisoformat`, since Python 3.11 parses the `Z` suffix natively.
  - **RUF100 (unused `noqa`):** remove the `# noqa: F401` comments that the defaults don't need. The `import app.config  # noqa: F401` lines in `test_required_modules_import` keep working.
  - **The automatic fixes** (import sorting, regex flag aliases, `from x import y`, `datetime.UTC`) are applied with `ruff check --fix`, without `--unsafe-fixes`, and reviewed in the diff.
- **Format everything in this change, in the implementation commit.** One mechanical reformat now keeps every later diff about content. The formatter doesn't touch string contents, so the examples, prompt and transcriptions are unchanged.
- **CI: two steps in the `test` job,** after `uv sync --locked` and before `pytest`:
  - `uv run ruff check .`;
  - `uv run ruff format --check .`.

  Running them before the tests fails fast on trivial problems. They use the locked version, so the results match local runs.
  Alternative: a separate `lint` job. Rejected for now, because it adds another uv setup for steps that take a second.
- **Scope `.` (the whole repository), limited to Python files.** ruff respects `.gitignore` and skips `.venv`. Running on `.` also catches Python files added anywhere later.
  - During implementation, ruff 0.17's formatter turned out to also format **Python code blocks inside Markdown files**: 78 `.md` files, including README, CLAUDE.md, the OpenSpec specs and archives, and the OpenSpec command files in `.claude/`. That would let `ruff format .` rewrite documentation, and make CI fail on doc edits.
  - `[tool.ruff] include = ["*.py", "*.pyi", "**/pyproject.toml"]` limits both lint and format to Python. Documentation stays out of scope.
- **Verification proves the code still behaves the same:** the 151 tests are run before and after, and the counts must match. The diff is reviewed, so no string literal changes, except the removed `noqa` comments and the `fromisoformat` line.

## Risks / Trade-offs

- [A large formatting diff mixes with the lint fixes] → They are separate steps of the same commit. The commit message says the formatting is mechanical, and `git diff -w` or `--word-diff` helps when reviewing.
- [ruff's defaults change on upgrade] → The version is pinned by `uv.lock`. Upgrading is a deliberate `uv lock --upgrade-package ruff`, followed by fixing whatever the new defaults report.
- [Default rules may flag idioms we want to keep] → Handled case by case with configuration (as with `Depends`) rather than blanket ignores, and documented here.
