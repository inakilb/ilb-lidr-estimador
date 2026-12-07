"""The CI workflow file (spec: ci-pipeline, "Pinned actions on a supported runtime")."""

import re

import pytest

from helpers import REPO_ROOT

WORKFLOW = REPO_ROOT / ".github" / "workflows" / "ci.yml"
USES_LINE = re.compile(r"^\s*(?:-\s+)?uses:\s*(?P<ref>.*)$")
# owner/repo@<full commit SHA> # vX.Y.Z
PINNED = re.compile(r"[\w.-]+/[\w.-]+@[0-9a-f]{40}\s+#\s+v\d+\.\d+\.\d+\s*")


def uses_lines() -> list[tuple[int, str]]:
    lines = WORKFLOW.read_text(encoding="utf-8").splitlines()
    return [
        (number, match["ref"])
        for number, line in enumerate(lines, start=1)
        if (match := USES_LINE.match(line))
    ]


def test_workflow_uses_actions():
    assert len(uses_lines()) >= 5  # checkout in 3 jobs, setup-uv in 2


def test_every_action_is_pinned_to_a_commit_sha_with_its_version():
    unpinned = [f"line {n}: {ref}" for n, ref in uses_lines() if not PINNED.fullmatch(ref)]
    assert not unpinned, "pin each action to a full commit SHA with a '# vX.Y.Z' comment:\n" + (
        "\n".join(unpinned)
    )


@pytest.mark.parametrize(
    ("ref", "pinned"),
    [
        ("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1", True),
        ("actions/checkout@v7", False),
        ("actions/checkout@v7.0.1", False),
        ("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1", False),  # no comment
        ("actions/checkout@3d3c42e # v7.0.1", False),  # short SHA
        ("actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # latest", False),
        ("actions/checkout@main", False),
    ],
)
def test_pin_pattern(ref, pinned):
    assert bool(PINNED.fullmatch(ref)) is pinned


def test_workflow_parses_and_keeps_its_jobs():
    yaml = pytest.importorskip("yaml")
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    jobs = workflow["jobs"]
    assert {"test", "docker", "live"} <= jobs.keys()
    for name in ("test", "docker", "live"):
        assert jobs[name]["steps"], name
    setup_uv = [
        step
        for job in jobs.values()
        for step in job["steps"]
        if "setup-uv" in str(step.get("uses", ""))
    ]
    assert len(setup_uv) == 2
    assert all(step["with"] == {"enable-cache": True, "prune-cache": True} for step in setup_uv)


def test_smoke_test_checks_every_api_route_without_llm_calls():
    """The smoke step reaches each API route without spending: an empty transcription for
    the estimation routes (422), plain GETs for the config routes (spec: ci-pipeline)."""
    text = WORKFLOW.read_text(encoding="utf-8")
    for route in ("/health", "/docs", "/api/v1/config", "/api/v1/context"):
        assert f"http://localhost:8000{route}" in text, route
    for route in ("/api/v1/estimate ", "/api/v1/estimate/stream "):
        assert f"POST {route}(vacia.json)" in text, route


def test_chat_smoke_test_runs_against_the_api_without_keys():
    """The chat UI step points the chat at the API started earlier and holds no API key
    (spec: ci-pipeline, smoke test of the chat UI)."""
    yaml = pytest.importorskip("yaml")
    workflow = yaml.safe_load(WORKFLOW.read_text(encoding="utf-8"))
    steps = workflow["jobs"]["test"]["steps"]
    names = [step.get("name", "") for step in steps]
    service = next(i for i, n in enumerate(names) if n.startswith("Start the service"))
    chat = next(i for i, n in enumerate(names) if n.startswith("Start the chat UI"))
    assert service < chat
    env = steps[chat]["env"]
    assert env["ESTIMATOR_API_BASE_URL"] == "http://localhost:8000"
    assert not [name for name in env if name.endswith("_API_KEY")]
