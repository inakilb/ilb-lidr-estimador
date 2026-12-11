"""CAG examples of every prompt version (examples.j2): shape, coverage, structure, arithmetic
(spec: estimation-examples)."""

import dataclasses
import math
import re
from collections import Counter

import pytest

from app.prompts.loader import available_versions, load_examples
from app.schemas.parameters import ProjectType
from app.schemas.prompts import EstimationExample
from helpers import REPO_ROOT

EXAMPLES = load_examples("v1")
# The structure and arithmetic rules apply to every example of every version.
ALL = [(f"{v}-{i}", e) for v in available_versions() for i, e in enumerate(load_examples(v), 1)]

SECTIONS = [
    "Task Breakdown",
    "Totals",
    "Assumptions",
    "Out of Scope",
    "Risks",
    "Recommended Team",
    "Estimated Duration",
]
RATE = 62.5
ALL_IDS = [name for name, _ in ALL]
ALL_EXAMPLES = [example for _, example in ALL]


def money(text: str) -> float:
    return float(text.replace(",", ""))


def sections(estimation: str) -> dict[str, str]:
    return dict(zip(SECTIONS, re.split(r"^### .+$", estimation, flags=re.MULTILINE)[1:]))


def task_rows(estimation: str) -> list[tuple[str, int, float]]:
    table = sections(estimation)["Task Breakdown"]
    return [
        (n, int(h), money(c))
        for n, h, c in re.findall(
            r"^\| (?!Task \|)([^|]+?) \| (\d+) \| ([\d,]+) \|$", table, re.MULTILINE
        )
    ]


def totals(estimation: str) -> dict[str, tuple[int, float]]:
    found = re.findall(
        r"\*\*(Subtotal|Contingency \(15%\)|Total):\*\* (\d+) h, ([\d,]+) EUR",
        sections(estimation)["Totals"],
    )
    return {k: (int(h), money(c)) for k, h, c in found}


def test_dataset_shape():
    assert len(EXAMPLES) == 7
    assert [f.name for f in dataclasses.fields(EstimationExample)] == [
        "meeting_summary",
        "estimation",
        "project_type",
    ]
    for example in EXAMPLES:
        assert isinstance(example, EstimationExample)
        assert example.meeting_summary.strip() and example.estimation.strip()
        assert example.project_type is None


def test_examples_only_in_the_template():
    assert not (REPO_ROOT / "app" / "context").exists()
    sample = EXAMPLES[0].estimation.splitlines()[0]  # the first example's title
    holders = [
        p.relative_to(REPO_ROOT).as_posix()
        for p in (REPO_ROOT / "app").rglob("*")
        if p.is_file() and p.suffix in {".py", ".j2"} and sample in p.read_text()
    ]
    assert sorted(holders) == [
        f"app/prompts/estimation/{v}/examples.j2" for v in available_versions()
    ]


def test_coverage_redsys_in_both_woocommerce_examples():
    shops = [e for e in EXAMPLES if "WooCommerce" in e.meeting_summary]
    assert len(shops) == 2
    for shop in shops:
        assert any("Redsys" in name for name, _, _ in task_rows(shop.estimation))


def test_corporate_site_lists_at_least_10_sections():
    corporate = next(e for e in EXAMPLES if "12 sections" in e.meeting_summary)
    listed = corporate.meeting_summary.split("12 sections:")[1].split(". They")[0]
    assert len(re.split(r",\s*(?:and\s+)?|\s+and\s+(?=[A-Z])", listed)) >= 10


@pytest.mark.parametrize("example", ALL_EXAMPLES, ids=ALL_IDS)
def test_english_and_structure(example):
    text = example.meeting_summary + example.estimation
    assert not re.search(r"[áéíóúñ¿¡]", text), "examples must be in English"
    assert example.estimation.startswith("## ")
    assert re.findall(r"^### (.+)$", example.estimation, re.MULTILINE) == SECTIONS
    for name in ("Assumptions", "Out of Scope", "Risks"):
        assert len(re.findall(r"^- ", sections(example.estimation)[name], re.MULTILINE)) >= 3


@pytest.mark.parametrize("example", ALL_EXAMPLES, ids=ALL_IDS)
def test_arithmetic_is_consistent(example):
    estimation = example.estimation
    rows = task_rows(estimation)
    assert len(rows) >= 8
    for name, hours, cost in rows:
        assert hours % 2 == 0, f"odd hours: {name}"
        assert cost == hours * RATE, f"row cost: {name}"
    t = totals(estimation)
    (sub_h, sub_c), (cont_h, cont_c), (tot_h, tot_c) = (
        t["Subtotal"],
        t["Contingency (15%)"],
        t["Total"],
    )
    assert (sub_h, sub_c) == (sum(h for _, h, _ in rows), sum(c for _, _, c in rows))
    assert cont_h % 2 == 0 and abs(cont_h - 0.15 * sub_h) <= 1 and cont_c == cont_h * RATE
    assert (tot_h, tot_c) == (sub_h + cont_h, sub_c + cont_c)
    totals_text = sections(estimation)["Totals"]
    assert "62.5 EUR/h" in totals_text and "exclude VAT" in totals_text


@pytest.mark.parametrize("example", ALL_EXAMPLES, ids=ALL_IDS)
def test_duration_matches_hours_and_team(example):
    s = sections(example.estimation)
    team_fte = sum(map(float, re.findall(r"\(([\d.]+) FTE\)", s["Recommended Team"])))
    match = re.search(r"\*\*(\d+) weeks\*\* with ([\d.]+) FTE", s["Estimated Duration"])
    assert match, "duration line not found"
    weeks, fte = int(match[1]), float(match[2])
    assert fte == team_fte
    assert weeks == math.ceil(totals(example.estimation)["Total"][0] / (fte * 30))


# --------------------------------------------------------------------------- version v3


def test_v3_has_three_or_more_examples_per_type():
    v3 = load_examples("v3")
    assert len(v3) == 18
    assert all(e.project_type is not None for e in v3)
    counts = Counter(e.project_type for e in v3)
    assert {t: counts[t] for t in ProjectType} == dict.fromkeys(ProjectType, 3)


def test_v3_keeps_the_v1_examples_unchanged():
    v3 = {e.meeting_summary: e.estimation for e in load_examples("v3")}
    for example in EXAMPLES:
        assert v3[example.meeting_summary] == example.estimation


def test_v3_classification_of_the_v1_examples():
    types = {e.meeting_summary: e.project_type for e in load_examples("v3")}
    titles = {e.estimation.splitlines()[0]: types[e.meeting_summary] for e in EXAMPLES}
    assert titles == {
        "## Inventory Management Web Platform": ProjectType.INTERNAL_TOOL,
        "## Real Estate Landing Page with CRM Integration": ProjectType.WEBSITE,
        "## SaaS Subscription Management Platform (MVP)": ProjectType.WEB_SAAS,
        "## Multilingual Corporate Website (WordPress, 12 Sections)": ProjectType.WEBSITE,
        "## Legacy Joomla Site Migration and Redesign to WordPress": ProjectType.WEBSITE,
        "## WooCommerce Shop with Correos Shipping and Redsys Payments": ProjectType.ECOMMERCE,
        "## WooCommerce Shop Synced with In-Store POS and Redsys Payments": ProjectType.ECOMMERCE,
    }
