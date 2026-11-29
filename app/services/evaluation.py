"""Automatic evaluation of a generated estimation (no LLM call, no network).

Adapted from the course's `session_2_live` branch (`evaluation.py`) to our Spanish output
and to the rules the system prompt imposes: blended rate of 62.5 EUR/h, even hours, 15%
contingency rounded to the nearest even hour, prices excluding VAT, weeks =
ceil(total hours / (FTE x 30)) and the Spanish number format.

`evaluate_estimation(text)` parses the Markdown and runs a fixed, ordered set of checks.
Each check is True (passed), False (failed) or None (not applicable: the part it needs is
missing, which another check already reports). Score = passed / applicable checks.
A text that is not an estimation (e.g. the "No puedo estimar esto…" answer) gets
`is_estimation=False` and no score.
"""

import math
import re
from dataclasses import dataclass, field

RATE_EUR_PER_HOUR = 62.5
CONTINGENCY_RATE = 0.15
HOURS_PER_FTE_WEEK = 30

SECTIONS = (
    "Desglose de tareas",
    "Totales",
    "Supuestos",
    "Fuera de alcance",
    "Riesgos",
    "Equipo recomendado",
    "Duración estimada",
)

CHECKS = (
    "title",
    "sections",
    "task_table",
    "row_costs",
    "even_hours",
    "subtotal",
    "contingency",
    "total",
    "vat_note",
    "duration",
    "number_format",
)

_TITLE_RE = re.compile(r"^##\s+\S", re.MULTILINE)
_SECTION_RE = re.compile(r"^###\s+(.+?)\s*$", re.MULTILINE)
_TABLE_HEADER_RE = re.compile(r"^\|\s*Tarea\s*\|\s*Horas\s*\|\s*Coste", re.MULTILINE)
_TABLE_ROW_RE = re.compile(
    r"^\|\s*(?P<task>[^|]+?)\s*\|\s*(?P<hours>\d+)\s*\|\s*(?P<cost>[\d.,]+)\s*(?:EUR|€)?\s*\|\s*$",
    re.MULTILINE,
)
_TOTAL_LINE_RE = re.compile(
    r"\*\*(?P<label>Subtotal|Contingencia[^:*]*|Total)\s*:\*\*\s*(?P<hours>\d+)\s*h\s*,\s*(?P<cost>[\d.,]+)",
    re.IGNORECASE,
)
_DURATION_RE = re.compile(
    r"\*\*(?P<weeks>\d+)\s+semanas?\*\*\s+con\s+(?P<fte>\d+(?:[.,]\d+)?)\s*FTE", re.IGNORECASE
)
_TEAM_FTE_RE = re.compile(r"\((?P<fte>\d+(?:[.,]\d+)?)\s*FTE\)")
_VAT_RE = re.compile(
    r"(excluy\w*|sin|no incluid\w*)[^.\n]{0,40}\bIVA\b|\bIVA\b[^.\n]{0,20}no incluid", re.IGNORECASE
)
_ENGLISH_THOUSANDS_RE = re.compile(r"\b\d{1,3}(?:,\d{3})+\b")


@dataclass(frozen=True)
class EstimationEvaluation:
    """Result of evaluating an estimation's structure and arithmetic."""

    is_estimation: bool
    score: float | None
    checks: dict[str, bool | None] = field(default_factory=dict)
    issues: tuple[str, ...] = ()

    @property
    def failed(self) -> list[str]:
        return [name for name, ok in self.checks.items() if ok is False]


def _amount(raw: str) -> int:
    """Read an amount in Spanish (14.375) or English (14,375) format as whole euros."""
    return int(re.sub(r"[.,]", "", raw))


def _fte(raw: str) -> float:
    return float(raw.replace(",", "."))


def _fmt(value: float) -> str:
    return f"{value:g}"


def _sections(text: str) -> dict[str, str]:
    """Map each `### heading` to its body (text up to the next heading)."""
    parts = re.split(r"^###\s+", text, flags=re.MULTILINE)
    out = {}
    for part in parts[1:]:
        heading, _, body = part.partition("\n")
        out[heading.strip()] = body
    return out


def evaluate_estimation(text: str) -> EstimationEvaluation:
    """Evaluate an estimation against the prompt's structural and arithmetic rules."""
    has_title = bool(_TITLE_RE.search(text))
    has_table = bool(_TABLE_HEADER_RE.search(text))
    if not has_title and not has_table:
        return EstimationEvaluation(is_estimation=False, score=None)

    checks: dict[str, bool | None] = dict.fromkeys(CHECKS)
    issues: list[str] = []
    sections = _sections(text)

    # title, sections
    checks["title"] = has_title
    if not has_title:
        issues.append("missing level-2 title (## ...)")
    found = tuple(_SECTION_RE.findall(text))
    checks["sections"] = found == SECTIONS
    if not checks["sections"]:
        missing = [s for s in SECTIONS if s not in found]
        detail = f"missing {', '.join(missing)}" if missing else "wrong order"
        issues.append(f"sections do not match the expected seven ({detail}); found: {list(found)}")

    # task table
    table_text = sections.get("Desglose de tareas", text if has_table else "")
    rows = [
        (m["task"], int(m["hours"]), _amount(m["cost"]))
        for m in _TABLE_ROW_RE.finditer(table_text)
        if m["task"].strip().lower() != "tarea"
    ]
    checks["task_table"] = has_table and bool(rows)
    if not checks["task_table"]:
        issues.append(
            "missing task table with columns Tarea | Horas | Coste (EUR) and at least one row"
        )

    # totals
    totals_text = sections.get("Totales", "")
    totals: dict[str, tuple[int, int]] = {}
    for m in _TOTAL_LINE_RE.finditer(totals_text):
        key = "contingency" if m["label"].lower().startswith("contingencia") else m["label"].lower()
        totals.setdefault(key, (int(m["hours"]), _amount(m["cost"])))

    if rows:
        bad = [
            f"{task} ({hours} h -> {cost})"
            for task, hours, cost in rows
            if cost != hours * RATE_EUR_PER_HOUR
        ]
        checks["row_costs"] = not bad
        if bad:
            issues.append(f"row costs are not hours x {_fmt(RATE_EUR_PER_HOUR)}: {'; '.join(bad)}")

    hour_figures = [h for _, h, _ in rows] + [h for h, _ in totals.values()]
    if hour_figures:
        odd = sorted({h for h in hour_figures if h % 2})
        checks["even_hours"] = not odd
        if odd:
            issues.append(f"odd hour figures: {odd}")

    row_hours, row_cost = sum(h for _, h, _ in rows), sum(c for *_, c in rows)
    if "subtotal" in totals and rows:
        sub_h, sub_c = totals["subtotal"]
        checks["subtotal"] = (sub_h, sub_c) == (row_hours, row_cost)
        if not checks["subtotal"]:
            issues.append(
                f"subtotal states {sub_h} h, {sub_c} EUR but the rows add up to {row_hours} h, {row_cost} EUR"
            )
    elif rows:
        checks["subtotal"] = False
        issues.append("missing subtotal line (**Subtotal:** N h, X EUR) in Totales")

    if "contingency" in totals and "subtotal" in totals:
        sub_h = totals["subtotal"][0]
        cont_h, cont_c = totals["contingency"]
        raw = sub_h * CONTINGENCY_RATE
        lower, upper = math.floor(raw / 2) * 2, math.ceil(raw / 2) * 2
        # nearest even number; on an exact tie (raw is an odd integer) either neighbour is fine
        if raw - lower < upper - raw:
            expected_hours = {lower}
        elif raw - lower > upper - raw:
            expected_hours = {upper}
        else:
            expected_hours = {lower, upper}
        checks["contingency"] = cont_h in expected_hours and cont_c == cont_h * RATE_EUR_PER_HOUR
        if not checks["contingency"]:
            expected_text = " or ".join(str(h) for h in sorted(expected_hours))
            issues.append(
                f"contingency states {cont_h} h, {cont_c} EUR; expected {expected_text} h "
                f"(15% of {sub_h} = {_fmt(round(raw, 2))}, nearest even) at {_fmt(RATE_EUR_PER_HOUR)} EUR/h"
            )
    elif "subtotal" in totals:
        checks["contingency"] = False
        issues.append("missing contingency line (**Contingencia (15%):** N h, X EUR) in Totales")

    if {"subtotal", "contingency", "total"} <= totals.keys():
        (sub_h, sub_c), (cont_h, cont_c), (tot_h, tot_c) = (
            totals["subtotal"],
            totals["contingency"],
            totals["total"],
        )
        checks["total"] = (tot_h, tot_c) == (sub_h + cont_h, sub_c + cont_c)
        if not checks["total"]:
            issues.append(
                f"total states {tot_h} h, {tot_c} EUR but subtotal + contingency = {sub_h + cont_h} h, {sub_c + cont_c} EUR"
            )
    elif {"subtotal", "contingency"} <= totals.keys():
        checks["total"] = False
        issues.append("missing total line (**Total:** N h, X EUR) in Totales")

    if totals_text:
        checks["vat_note"] = bool(_VAT_RE.search(totals_text))
        if not checks["vat_note"]:
            issues.append("totals do not state that prices exclude VAT (IVA)")

    # duration
    duration = _DURATION_RE.search(sections.get("Duración estimada", ""))
    team_ftes = [
        _fte(m["fte"]) for m in _TEAM_FTE_RE.finditer(sections.get("Equipo recomendado", ""))
    ]
    if duration and "total" in totals:
        weeks, fte = int(duration["weeks"]), _fte(duration["fte"])
        expected = math.ceil(totals["total"][0] / (fte * HOURS_PER_FTE_WEEK)) if fte else None
        team_fte = round(sum(team_ftes), 2)
        problems = []
        if expected is not None and weeks != expected:
            problems.append(
                f"duration states {weeks} weeks; ceil({totals['total'][0]} / ({_fmt(fte)} x {HOURS_PER_FTE_WEEK})) = {expected}"
            )
        if team_ftes and abs(team_fte - fte) > 1e-9:
            problems.append(
                f"duration uses {_fmt(fte)} FTE but the team adds up to {_fmt(team_fte)} FTE"
            )
        checks["duration"] = not problems and expected is not None
        issues.extend(problems)
    elif "total" in totals and "Duración estimada" in sections:
        checks["duration"] = False
        issues.append("duration line not found (**N semanas** con F FTE)")
    # without a total (already reported) or a duration section (reported by `sections`),
    # the duration check is not applicable

    # number format: amounts in the table and the totals must not use ',' as thousands separator
    amounts_text = (
        " ".join(m["cost"] for m in _TABLE_ROW_RE.finditer(table_text))
        + " "
        + " ".join(m["cost"] for m in _TOTAL_LINE_RE.finditer(totals_text))
    )
    if amounts_text.strip():
        english = sorted(set(_ENGLISH_THOUSANDS_RE.findall(amounts_text)))
        checks["number_format"] = not english
        if english:
            issues.append(
                f"amounts use ',' as thousands separator (Spanish format is 1.250): {english[:5]}"
            )

    applicable = [ok for ok in checks.values() if ok is not None]
    score = round(sum(applicable) / len(applicable), 3) if applicable else 0.0
    return EstimationEvaluation(
        is_estimation=True, score=score, checks=checks, issues=tuple(issues)
    )
