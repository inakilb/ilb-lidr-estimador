# Proposal

## Why

Every CI run shows "Node.js 20 is deprecated" warnings: our workflow uses `actions/checkout@v4` and `astral-sh/setup-uv@v6`, which target Node 20. GitHub currently forces them onto Node 24, so they still work, but that grace period is meant to end. Both actions have Node 24 releases: `actions/checkout` v7.0.1 and `astral-sh/setup-uv` v10.4.0.

The workflow also references the actions by **movable tags** (`@v4`, `@v6`). Whoever controls a tag can point it at different code, which is how the 2025 `tj-actions` supply-chain attack worked. setup-uv itself stopped publishing major tags from v8 on for that reason (`@v10` doesn't exist) and recommends an exact version or, better, a commit SHA.

## What Changes

- **Update the three `actions/checkout` uses** to v7.0.1 and the **two `astral-sh/setup-uv` uses** to v10.4.0, both on Node 24.
- **Pin each action to its full commit SHA,** with the version as a comment: `uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1`. The SHAs were resolved from the GitHub API for the release tags.
- **Keep the uv cache behavior explicit** (`enable-cache: true`, as today). The breaking changes between v6 and v10 are checked in the design. The one that affects us is that cache pruning is off by default from v9 on; it's set back to `prune-cache: true`, so the cache keeps only what the build needs, as with v6.
- **A test that keeps actions pinned** (`tests/test_ci_workflow.py`): every `uses:` in the workflow must be a 40-character commit SHA followed by a `# vX.Y.Z` comment. A future edit that goes back to a tag fails `uv run pytest`.
- **Docs:** a short note in the README CI section and in CLAUDE.md on how actions are pinned and how to update them.

## Capabilities

### New Capabilities

None.

### Modified Capabilities

- `ci-pipeline`: a new requirement, "Pinned actions on a supported runtime": actions pinned to commit SHAs with a version comment, on a non-deprecated Node runtime when updated, enforced by a test.

## Impact

- Changed: `.github/workflows/ci.yml` (5 `uses:` lines, `prune-cache` on the 2 setup-uv steps), README.md, CLAUDE.md.
- New: `tests/test_ci_workflow.py`.
- No change to the jobs' steps, the app, the Docker image or the cost of the live job.
- Out of scope:
  - Dependabot for automatic action updates (it would open pull requests on GitHub; it can be added later, and it understands SHA pins with version comments);
  - the uv version inside the Docker image (`Dockerfile`, pinned separately).
