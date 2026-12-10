"""The live-run checker, tested offline (spec: ci-pipeline, "Live checker tested offline")."""

import importlib.util
import json

import pytest

from helpers import PARAMS, REPO_ROOT

SPEC = importlib.util.spec_from_file_location(
    "check_live_estimation", REPO_ROOT / "scripts" / "check_live_estimation.py"
)
checker = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(checker)

KEY = "sk-ant-api03-LIVE-CHECK-FAKE-KEY"
REQUEST_ID = "5b2c4d6e-0000-4000-8000-000000000001"
TRANSCRIPTION = "Reunión con Quesería Alcudia: quieren una tienda online con envíos refrigerados."
ISSUE = "duration states 3 weeks; ceil(80 / (1.5 x 30)) = 2"


def good_body() -> dict:
    return {
        "estimation": "## Estimación: Tienda online\n\n...",
        "model": "claude-haiku-4-5",
        "provider": "anthropic",
        "usage": {
            "input_tokens": 111,
            "output_tokens": 828,
            "cache_read_input_tokens": 0,
            "cache_creation_input_tokens": 6736,
        },
        "estimated_cost_usd": 0.012671,
        "use_examples": True,
        "validation": {
            "is_estimation": True,
            "score": 1.0,
            "checks": {"title": True, "sections": True, "contingency": None},
            "issues": [],
        },
    }


def event(name: str, **fields) -> dict:
    return {
        "event": name,
        "request_id": REQUEST_ID,
        "logger": "app.services.llm_service",
        "level": "info",
        "timestamp": "2026-11-29T21:35:40.000000Z",
        **fields,
    }


def good_log() -> list:
    """Like a real APP_ENV=production server.log: uvicorn's first lines, then JSON."""
    return [
        "INFO:     Started server process [1234]",
        "INFO:     Waiting for application startup.",
        {
            "event": "app_started",
            "logger": "app.main",
            "level": "info",
            "environment": "production",
        },
        {"event": "Application startup complete.", "logger": "uvicorn.error", "level": "info"},
        {**event("request_completed", path="/health", status_code=200), "request_id": "health-1"},
        event(
            "estimation_generated",
            model="claude-haiku-4-5",
            model_snapshot="claude-haiku-4-5-20251001",
            provider_request_id="req_011ChXoHsRM5fNojVRw6vZbQ",
            cost_usd=0.012671,
            llm_duration_ms=8499.1,
            transcription_chars=len(TRANSCRIPTION),
        ),
        event("estimation_evaluated", is_estimation=True, score=1.0, failed=[]),
        event("request_completed", path="/api/v1/estimate", status_code=200),
    ]


@pytest.fixture
def run(tmp_path, monkeypatch):
    """Write the files of a live run (good by default) and call the checker on them."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.delenv("GITHUB_STEP_SUMMARY", raising=False)

    def _run(
        *,
        status="200",
        body=None,
        headers=None,
        log=None,
        min_score="0.8",
        summary_file=None,
    ):
        body = good_body() if body is None else body
        headers = (
            f"HTTP/1.1 200 OK\r\ncontent-type: application/json\r\nX-Request-ID: {REQUEST_ID}\r\n\r\n"
            if headers is None
            else headers
        )
        log = good_log() if log is None else log
        (tmp_path / "estimate.json").write_text(
            body if isinstance(body, str) else json.dumps(body), encoding="utf-8"
        )
        (tmp_path / "headers.txt").write_text(headers, encoding="utf-8")
        (tmp_path / "server.log").write_text(
            "\n".join(line if isinstance(line, str) else json.dumps(line) for line in log) + "\n",
            encoding="utf-8",
        )
        (tmp_path / "request.json").write_text(
            json.dumps({"description": TRANSCRIPTION, **PARAMS}), encoding="utf-8"
        )
        if summary_file:
            monkeypatch.setenv("GITHUB_STEP_SUMMARY", str(summary_file))
        argv = [
            "--status",
            status,
            "--body",
            str(tmp_path / "estimate.json"),
            "--headers",
            str(tmp_path / "headers.txt"),
            "--log",
            str(tmp_path / "server.log"),
            "--transcription",
            str(tmp_path / "request.json"),
            "--min-score",
            min_score,
        ]
        return checker.main(argv)

    return _run


def with_validation(**changes) -> dict:
    body = good_body()
    body["validation"].update(changes)
    return body


def replace_event(name: str, **fields) -> list:
    return [
        {**line, **fields} if isinstance(line, dict) and line.get("event") == name else line
        for line in good_log()
    ]


# --------------------------------------------------------------------------- passing runs


def test_good_run_passes_and_writes_the_summary(run, tmp_path, capsys):
    summary_file = tmp_path / "summary.md"
    assert run(summary_file=summary_file) == 0
    out = capsys.readouterr().out
    assert "::error" not in out and "::warning" not in out
    assert "0 failure(s), 0 warning(s)" in out
    summary = summary_file.read_text(encoding="utf-8")
    assert "## Live estimation: ✅ Passed" in summary
    for value in (
        "claude-haiku-4-5-20251001",
        "0.012671",
        "8499.1",
        "111 / 828 / 0 / 6736",
        REQUEST_ID,
        "req_011ChXoHsRM5fNojVRw6vZbQ",
        "(0.8)",
    ):
        assert value in summary, value


def test_summary_printed_without_github(run, capsys):
    assert run() == 0
    assert "## Live estimation: ✅ Passed" in capsys.readouterr().out


def test_imperfect_score_passes_with_a_warning(run, tmp_path, capsys):
    body = with_validation(score=0.9, checks={"title": True, "duration": False}, issues=[ISSUE])
    summary_file = tmp_path / "summary.md"
    assert run(body=body, summary_file=summary_file) == 0
    out = capsys.readouterr().out
    assert "::warning title=Live estimation evaluation::score 0.9 (failed: duration)" in out
    assert ISSUE in out and "::error" not in out
    assert "⚠️ Passed with warnings" in summary_file.read_text(encoding="utf-8")


def test_score_equal_to_the_minimum_passes(run):
    assert run(body=with_validation(score=0.8, issues=[ISSUE]), min_score="0.8") == 0


def test_lowercase_header_and_redirect_headers(run):
    headers = f"HTTP/1.1 100 Continue\r\n\r\nHTTP/1.1 200 OK\r\nx-request-id: {REQUEST_ID}\r\n\r\n"
    assert run(headers=headers) == 0


# --------------------------------------------------------------------------- failures


def no_line(name: str) -> list:
    return [
        line for line in good_log() if not (isinstance(line, dict) and line.get("event") == name)
    ]


FAILURES = {
    "status": ({"status": "502"}, "returned HTTP 502"),
    "body-not-json": ({"body": "<html>Bad gateway</html>"}, "response body is not JSON"),
    "empty-estimation": ({"body": {**good_body(), "estimation": "  "}}, "empty estimation"),
    "no-request-id": (
        {"headers": "HTTP/1.1 200 OK\r\ncontent-type: application/json\r\n\r\n"},
        "no X-Request-ID header",
    ),
    "validation-null": ({"body": {**good_body(), "validation": None}}, "has no validation"),
    "not-an-estimation": (
        {"body": with_validation(is_estimation=False, score=None)},
        "is_estimation is false",
    ),
    "low-score": (
        {"body": with_validation(score=0.7, checks={"subtotal": False}, issues=[ISSUE])},
        "validation.score 0.7 is below the minimum 0.8",
    ),
    "non-json-after-startup": (
        {"log": [*good_log()[:4], "Traceback (most recent call last):", *good_log()[4:]]},
        "line 5 is not JSON",
    ),
    "no-json-at-all": (
        {"log": ["INFO:     Started server process [1]", "plain text only"]},
        "no JSON lines",
    ),
    "no-generated-event": (
        {"log": no_line("estimation_generated")},
        "exactly one estimation_generated",
    ),
    "duplicated-generated-event": (
        {"log": [*good_log(), good_log()[5]]},
        "found 2",
    ),
    "request-id-mismatch": (
        {"log": replace_event("estimation_generated", request_id="other-request")},
        "with request_id " + REQUEST_ID,
    ),
    "no-provider-request-id": (
        {"log": replace_event("estimation_generated", provider_request_id=None)},
        "no valid provider_request_id",
    ),
    "cost-not-a-number": (
        {"log": replace_event("estimation_generated", cost_usd="0.01")},
        "no valid cost_usd",
    ),
    "no-llm-duration": (
        {"log": replace_event("estimation_generated", llm_duration_ms=None)},
        "no valid llm_duration_ms",
    ),
    "no-evaluated-event": (
        {"log": no_line("estimation_evaluated")},
        "one estimation_evaluated",
    ),
    "key-in-log": (
        {"log": [*good_log(), event("oops", authorization=f"Bearer {KEY}")]},
        "API key appears",
    ),
    "transcription-in-log": (
        {"log": [*good_log(), event("oops", text=TRANSCRIPTION)]},
        "transcription text appears",
    ),
    "transcription-start-in-log": (
        {"log": [*good_log(), event("oops", preview=TRANSCRIPTION[:50] + "…")]},
        "transcription text appears",
    ),
    "transcription-in-plain-text-line": (
        {"log": [*good_log()[:2], TRANSCRIPTION, *good_log()[2:]]},
        "transcription text appears",
    ),
    "invalid-min-score": ({"min_score": "high"}, "invalid --min-score"),
    "min-score-out-of-range": ({"min_score": "1.5"}, "invalid --min-score"),
}


@pytest.mark.parametrize(("case", "expected"), FAILURES.values(), ids=FAILURES.keys())
def test_each_problem_fails_with_a_clear_message(run, tmp_path, capsys, case, expected):
    summary_file = tmp_path / "summary.md"
    assert run(**case, summary_file=summary_file) == 1
    out = capsys.readouterr().out
    errors = [line for line in out.splitlines() if line.startswith("::error")]
    assert errors and any(expected in line for line in errors), out
    assert "❌ Failed" in summary_file.read_text(encoding="utf-8")


def test_all_failures_are_reported_at_once(run, capsys):
    assert run(status="502", log=no_line("estimation_evaluated"), min_score="2") == 1
    errors = [line for line in capsys.readouterr().out.splitlines() if line.startswith("::error")]
    assert len(errors) == 3


def test_key_check_skipped_when_no_key_is_set(run, monkeypatch):
    monkeypatch.delenv("ANTHROPIC_API_KEY")
    assert run() == 0
