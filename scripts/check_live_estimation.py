"""Check a live estimation run: the response, its evaluation and the server's JSON log.

Used by the manual `live` job in `.github/workflows/ci.yml`, after the service (started with
`APP_ENV=production`) has answered `POST /api/v1/estimate`:

    python3 scripts/check_live_estimation.py --status 200 --body estimate.json \\
        --headers headers.txt --log server.log \\
        --transcription transcripciones/curso-landing.json --min-score 0.8

Every failed check is listed and the exit code is 1 if there is any. A score at or above
`--min-score` but below 1.0 passes with a GitHub `::warning` annotation listing the issues.
A Markdown summary is appended to `$GITHUB_STEP_SUMMARY` (printed when it is not set).
The API key is read from `ANTHROPIC_API_KEY` in the environment, never from an argument.
Standard library only, so it runs without the project's virtual environment.
"""

from __future__ import annotations  # also runs on an older system python3

import argparse
import json
import os
import sys
from pathlib import Path
from typing import Any

REQUEST_ID_HEADER = "x-request-id"
GENERATED_EVENT = "estimation_generated"
EVALUATED_EVENT = "estimation_evaluated"
GENERATED_FIELDS = ("provider_request_id", "cost_usd", "llm_duration_ms")
# A leak of the transcription's opening is a leak too.
TRANSCRIPTION_PREFIX_CHARS = 40


def parse_args(argv: list[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--status", required=True, help="HTTP status code of the response")
    parser.add_argument("--body", required=True, type=Path, help="response body (JSON)")
    parser.add_argument("--headers", required=True, type=Path, help="response headers (curl -D)")
    parser.add_argument("--log", required=True, type=Path, help="server log (JSON lines)")
    parser.add_argument(
        "--transcription",
        required=True,
        type=Path,
        help='request body {"description": ..., "project_type": ..., ...}',
    )
    parser.add_argument("--min-score", default="0.8", help="minimum validation.score, 0 to 1")
    return parser.parse_args(argv)


def read_headers(path: Path) -> dict[str, str]:
    """Headers from `curl -D` output, names lower-cased; the last response wins."""
    headers: dict[str, str] = {}
    for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
        if line.upper().startswith("HTTP/"):
            headers = {}
        name, sep, value = line.partition(":")
        if sep and name.strip():
            headers[name.strip().lower()] = value.strip()
    return headers


def read_log(path: Path) -> tuple[list[dict[str, Any]], list[str]]:
    """Parse the log: plain-text lines are only allowed before the first JSON line."""
    events: list[dict[str, Any]] = []
    problems: list[str] = []
    for number, line in enumerate(path.read_text(encoding="utf-8").splitlines(), start=1):
        if not line.strip():
            continue
        try:
            event = json.loads(line)
        except json.JSONDecodeError:
            event = None
        if isinstance(event, dict):
            events.append(event)
        elif events:  # after startup, every line must be a JSON object
            problems.append(f"server log line {number} is not JSON: {line[:120]!r}")
    if not events:
        problems.append("server log has no JSON lines (is APP_ENV=production set?)")
    return events, problems


def decoded_text(events: list[dict[str, Any]]) -> str:
    """Every string inside the events, decoded: the JSON renderer escapes non-ASCII
    characters (`Reunión` is written `Reuni\\u00f3n`), so the raw file alone can hide a leak."""
    found: list[str] = []

    def walk(value: Any) -> None:
        if isinstance(value, str):
            found.append(value)
        elif isinstance(value, dict):
            for key, item in value.items():
                found.append(str(key))
                walk(item)
        elif isinstance(value, list):
            for item in value:
                walk(item)

    for event in events:
        walk(event)
    return "\n".join(found)


def check(args: argparse.Namespace) -> tuple[list[str], list[str], dict[str, Any]]:
    """Run every check. Returns (failures, warnings, values for the summary)."""
    failures: list[str] = []
    warnings: list[str] = []
    values: dict[str, Any] = {}

    try:
        min_score = float(args.min_score)
    except ValueError:
        min_score = -1.0
    if not 0 <= min_score <= 1:
        failures.append(f"invalid --min-score {args.min_score!r}: use a number from 0 to 1")
        min_score = 1.0
    values["min_score"] = min_score

    # response
    if str(args.status) != "200":
        failures.append(f"POST /api/v1/estimate returned HTTP {args.status}, expected 200")
    try:
        body = json.loads(args.body.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as e:
        body = {}
        failures.append(f"response body is not JSON: {e}")
    if not isinstance(body, dict):
        body = {}
    if not str(body.get("estimation") or "").strip():
        failures.append("response has an empty estimation")
    request_id = read_headers(args.headers).get(REQUEST_ID_HEADER)
    if not request_id:
        failures.append("response has no X-Request-ID header")
    values.update(request_id=request_id, model=body.get("model"), usage=body.get("usage"))

    # evaluation
    validation = body.get("validation")
    if not isinstance(validation, dict):
        failures.append("response has no validation (was evaluate=false sent?)")
    elif not validation.get("is_estimation"):
        failures.append("validation.is_estimation is false: the answer is not an estimation")
    else:
        score = validation.get("score")
        issues = list(validation.get("issues") or [])
        failed = [name for name, ok in (validation.get("checks") or {}).items() if ok is False]
        values.update(score=score, failed=failed)
        if not isinstance(score, (int, float)) or score < min_score:
            failures.append(
                f"validation.score {score} is below the minimum {min_score}; "
                f"failed checks: {failed}; issues: {issues}"
            )
        elif score < 1:
            warnings.append(f"score {score} (failed: {', '.join(failed)}): {'; '.join(issues)}")

    # log
    try:
        raw_log = args.log.read_text(encoding="utf-8")
        events, problems = read_log(args.log)
    except OSError as e:
        raw_log, events, problems = "", [], [f"cannot read the server log: {e}"]
    failures.extend(problems)

    if events:
        generated = [e for e in events if e.get("event") == GENERATED_EVENT]
        mine = [e for e in generated if request_id and e.get("request_id") == request_id]
        if len(mine) != 1:
            failures.append(
                f"expected exactly one {GENERATED_EVENT} event with request_id {request_id}, "
                f"found {len(mine)} (and {len(generated)} {GENERATED_EVENT} in total)"
            )
        else:
            event = mine[0]
            values["generated"] = event
            for name in GENERATED_FIELDS:
                value = event.get(name)
                ok = (
                    bool(value)
                    if name == "provider_request_id"
                    else isinstance(value, (int, float)) and not isinstance(value, bool)
                )
                if not ok:
                    failures.append(f"{GENERATED_EVENT} has no valid {name} (got {value!r})")
        evaluated = [
            e
            for e in events
            if e.get("event") == EVALUATED_EVENT
            and request_id
            and e.get("request_id") == request_id
        ]
        if len(evaluated) != 1:
            failures.append(
                f"expected one {EVALUATED_EVENT} event with request_id {request_id}, "
                f"found {len(evaluated)}"
            )

    # secrecy: on the file itself (raw and decoded), not on GitHub's masked display
    haystacks = (raw_log, decoded_text(events))
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if key and any(key in text for text in haystacks):
        failures.append("the API key appears in the server log")
    try:
        transcription = json.loads(args.transcription.read_text(encoding="utf-8"))["description"]
    except (OSError, json.JSONDecodeError, KeyError, TypeError) as e:
        failures.append(f"cannot read the transcription file: {e}")
    else:
        # the whole text, or its opening (a truncated leak), must not appear
        text = " ".join(str(transcription).split())
        needles = {text, text[:TRANSCRIPTION_PREFIX_CHARS]} - {""}
        normalized = [" ".join(h.split()) for h in haystacks]
        if any(needle in h for needle in needles for h in normalized):
            failures.append("the transcription text appears in the server log")

    return failures, warnings, values


def summary(failures: list[str], warnings: list[str], values: dict[str, Any]) -> str:
    """Markdown for the GitHub job summary."""
    event = values.get("generated") or {}
    usage = values.get("usage") or {}

    def cell(value: Any) -> str:
        return "—" if value in (None, "", []) else f"`{value}`"

    rows = [
        ("Model", cell(values.get("model"))),
        ("Model snapshot", cell(event.get("model_snapshot"))),
        (
            "Tokens (input / output / cache read / cache write)",
            " / ".join(
                str(usage.get(k, "—"))
                for k in (
                    "input_tokens",
                    "output_tokens",
                    "cache_read_input_tokens",
                    "cache_creation_input_tokens",
                )
            ),
        ),
        ("Cost (USD)", cell(event.get("cost_usd"))),
        ("LLM duration (ms)", cell(event.get("llm_duration_ms"))),
        ("Score (minimum)", f"{cell(values.get('score'))} ({values.get('min_score')})"),
        ("Failed checks", cell(", ".join(values.get("failed") or []))),
        ("Request ID", cell(values.get("request_id"))),
        ("Provider request ID", cell(event.get("provider_request_id"))),
    ]
    result = "❌ Failed" if failures else ("⚠️ Passed with warnings" if warnings else "✅ Passed")
    lines = [
        f"## Live estimation: {result}",
        "",
        "| | |",
        "| --- | --- |",
        *(f"| {name} | {value} |" for name, value in rows),
    ]
    if failures:
        lines += ["", "**Failures:**", "", *(f"- {f}" for f in failures)]
    if warnings:
        lines += ["", "**Warnings:**", "", *(f"- {w}" for w in warnings)]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = parse_args(sys.argv[1:] if argv is None else argv)
    failures, warnings, values = check(args)

    for warning in warnings:
        print(f"::warning title=Live estimation evaluation::{warning}")
    for failure in failures:
        print(f"::error title=Live estimation::{failure}")

    text = summary(failures, warnings, values)
    summary_file = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary_file:
        with open(summary_file, "a", encoding="utf-8") as f:
            f.write(text)
    else:
        print(text)

    print(f"live check: {len(failures)} failure(s), {len(warnings)} warning(s)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
