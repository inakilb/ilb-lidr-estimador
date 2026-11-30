# Design

## Context

- **`.github/workflows/ci.yml` has three jobs:**
  - `test` uses `actions/checkout@v4` and `astral-sh/setup-uv@v6` with `enable-cache: true`;
  - `docker` uses `actions/checkout@v4`;
  - `live` uses `actions/checkout@v4` and `astral-sh/setup-uv@v6` with `enable-cache: true`.
- **The last runs show a Node.js 20 deprecation annotation per job.**
- **Latest releases** (GitHub API, 29/11/2026): `actions/checkout` v7.0.1 (commit `3d3c42e5aac5ba805825da76410c181273ba90b1`, also tagged `v7`) and `astral-sh/setup-uv` v10.4.0 (commit `1db35dd8eee11c5894872e0b383ae6c406cf738d`; `v10` doesn't exist). Both declare `using: node24`.
- **`actions/checkout` breaking changes since v4:**
  - v5: Node 24, needs runner ≥ 2.327.1, which GitHub-hosted runners meet;
  - v6: persisted credentials move to a separate file;
  - v7: refuses to check out fork pull requests in `pull_request_target` and `workflow_run`, and moves to ESM.

  We use none of those events and run no git commands with the persisted token, so nothing changes for us.
- **`astral-sh/setup-uv` breaking changes since v6:**
  - v7: Node 24, and the deprecated `server-url` input is removed (we don't use it);
  - v8: immutable releases, no major or minor tags, and the old `manifest-file` format is removed (not used);
  - v9: `prune-cache` defaults to `false`;
  - v10: `enable-cache: auto` turns caching off for `pull_request_target`, `workflow_run` and `release`.

  We set `enable-cache: true` explicitly, and we don't use those events. The `cache-dependency-glob` default still includes `**/uv.lock`.

## Goals / Non-Goals

**Goals:**

- No Node.js 20 deprecation warnings.
- Immutable references to third-party code in CI.
- Same behavior as today: same steps, cache keyed on `uv.lock`, same results.

**Non-Goals:**

- Automated update pull requests (Dependabot or Renovate).
- Pinning the uv version itself. setup-uv installs the latest uv, as today. The lock file and `uv sync --locked` pin the dependencies, and the Docker image pins its own uv.

## Decisions

- **Pin to commit SHAs with version comments,** rather than exact tags (`@v10.4.0`).
  - Tags can be moved or recreated. setup-uv's releases are immutable, but checkout's tags are ordinary git tags.
  - A SHA can't change. The comment keeps it readable and is the format Dependabot and Renovate update, if one is added later.
  - The SHAs come from `GET /repos/<owner>/<repo>/git/ref/tags/<tag>`. Both refs point directly to commits (lightweight tags), so the SHA is the commit.
- **`prune-cache: true` on both setup-uv steps.** With v6, the cache was pruned before saving, keeping it small. v9 turned that off by default to reduce PyPI load: cached wheels are kept instead of re-downloaded, at the cost of a larger GitHub Actions cache.
  - Our cache is small (about 70 packages), and the GitHub cache limit is per repository. Keeping v6's behavior is the conservative choice.
  - Alternative: accept the new default. It's reasonable too; it's documented here in case the cache size ever matters.
- **Test the pinning offline** (`tests/test_ci_workflow.py`):
  - read the workflow text and find every `uses:` line;
  - assert `owner/repo@<40 hex> # v<major>.<minor>.<patch>`, with an error listing the offending lines;
  - also parse the YAML (PyYAML is already installed through `uvicorn[standard]`; the test skips if it's missing) to check that each job still has its steps.

  The runtime check (Node 24) needs the network, so it isn't in the test. It's checked when updating, by reading each action's `action.yml`, and recorded here.
- **Verification on GitHub:** after the push, the `push` run and a manual `live` run must pass with no Node.js 20 annotation, and the setup-uv step logs must show the cache being restored or saved.

## Risks / Trade-offs

- [SHA pins don't get security fixes automatically] → That's the point of pinning: updates are deliberate. The README note explains how to update, and Dependabot can automate it later.
- [A future checkout or setup-uv release deprecates Node 24] → The same procedure applies: resolve the new SHAs, read the release notes, and update the comment and the test still passes.
- [The cache starts cold after the update] → The cache key includes the action version, so the first run reinstalls. That happens once.
