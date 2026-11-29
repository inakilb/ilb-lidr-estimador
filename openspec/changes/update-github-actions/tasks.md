# Tasks

## 1. Workflow

- [ ] 1.1 `.github/workflows/ci.yml`: the three `actions/checkout@v4` become `actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`
- [ ] 1.2 The two `astral-sh/setup-uv@v6` become `astral-sh/setup-uv@1db35dd8eee11c5894872e0b383ae6c406cf738d # v10.4.0`, keeping `enable-cache: true` and adding `prune-cache: true`
- [ ] 1.3 Re-check before committing: both SHAs still match their tags in the GitHub API, and both `action.yml` declare `node24`

## 2. Tests

- [ ] 2.1 `tests/test_ci_workflow.py`: every `uses:` is pinned to a 40-character SHA with a `# vX.Y.Z` comment (failure lists the lines); the workflow parses and the `test`, `docker` and `live` jobs keep their steps; a tag reference is rejected (check the pattern against a sample line)
- [ ] 2.2 Run `uv run pytest`, `ruff check` and `ruff format --check`: all pass

## 3. Verification

- [ ] 3.1 After the push, you check the `push` run: all jobs pass, no "Node.js 20 is deprecated" annotation, and the setup-uv step shows the cache saved
- [ ] 3.2 You run the manual `live` job: it passes, with no runtime deprecation annotation

## 4. Documentation

- [ ] 4.1 README "Tests y CI": actions pinned to commit SHAs with the version as a comment, and how to update them (release notes, SHA from the tag, test)
- [ ] 4.2 CLAUDE.md: the pinning rule for workflow actions
