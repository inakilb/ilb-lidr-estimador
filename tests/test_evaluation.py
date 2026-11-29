"""Automatic evaluation of generated estimations (spec: estimation-evaluation)."""

import pytest

from app.services.evaluation import CHECKS, evaluate_estimation
from helpers import REPO_ROOT

FIXTURES = REPO_ROOT / "tests" / "fixtures" / "estimations"

# Real outputs from earlier live runs, and the checks they fail (found by hand first).
EXPECTED_FAILURES = {
    "curso-landing": [],
    "tienda-vinos": [],
    "inyeccion": ["duration"],
    "reunion-larga-restaurantes": ["subtotal", "duration"],
    "reunion-corta-portal-saas": ["duration", "number_format"],
}

VALID = """## Estimación: Web corporativa

### Desglose de tareas

| Tarea | Horas | Coste (EUR) |
|------|------:|-----------:|
| Diseño | 20 | 1.250 |
| Desarrollo | 40 | 2.500 |
| Testing | 10 | 625 |

### Totales

- **Subtotal:** 70 h, 4.375 EUR
- **Contingencia (15%):** 10 h, 625 EUR
- **Total:** 80 h, 5.000 EUR
- **Tarifa media:** 62,5 EUR/h
- Todos los precios excluyen IVA.

### Supuestos

- El cliente aporta los textos.

### Fuera de alcance

- Hosting.

### Riesgos

- **Contenido tardío:** retrasa el lanzamiento.

### Equipo recomendado

- 1 Desarrollador WordPress (1,0 FTE)
- 1 Diseñador UI/UX (0,5 FTE)

### Duración estimada

**2 semanas** con 1,5 FTE (80 h a 30 horas productivas por FTE por semana).
"""


def broken(old: str, new: str) -> str:
    assert old in VALID, old
    return VALID.replace(old, new)


# --------------------------------------------------------------------------- real outputs


@pytest.mark.parametrize("name", sorted(EXPECTED_FAILURES))
def test_real_outputs_fail_exactly_the_known_checks(name):
    result = evaluate_estimation((FIXTURES / f"{name}.md").read_text())
    assert result.is_estimation
    assert result.failed == EXPECTED_FAILURES[name]
    assert len(result.issues) == len(EXPECTED_FAILURES[name])
    assert (result.score == 1.0) == (not EXPECTED_FAILURES[name])
    assert None not in result.checks.values()


def test_long_meeting_issues_state_the_figures():
    result = evaluate_estimation((FIXTURES / "reunion-larga-restaurantes.md").read_text())
    assert any("464 h" in i and "444 h" in i for i in result.issues)
    assert any("9 weeks" in i and "= 6" in i for i in result.issues)


def test_refusal_is_not_an_estimation():
    result = evaluate_estimation((FIXTURES / "no-es-proyecto.md").read_text())
    assert (result.is_estimation, result.score, result.checks, result.issues) == (
        False,
        None,
        {},
        (),
    )


# --------------------------------------------------------------------------- synthetic


def test_valid_estimation_passes_every_check():
    result = evaluate_estimation(VALID)
    assert result.score == 1.0 and result.issues == ()
    assert list(result.checks) == list(CHECKS) and all(result.checks.values())


@pytest.mark.parametrize(
    ("text", "failed"),
    [
        (broken("## Estimación: Web corporativa", "Estimación: Web corporativa"), ["title"]),
        (broken("### Supuestos", "### Hipótesis"), ["sections"]),
        (broken("| Testing | 10 | 625 |", "| Testing | 10 | 600 |\n"), ["row_costs", "subtotal"]),
        (
            broken("| Testing | 10 | 625 |", "| Testing | 9 | 562 |").replace(
                "70 h, 4.375", "69 h, 4.312"
            ),
            ["row_costs", "even_hours", "total"],  # 15% of 69 = 10.35 -> 10 h is still right
        ),
        (
            broken("**Subtotal:** 70 h, 4.375 EUR", "**Subtotal:** 72 h, 4.500 EUR"),
            ["subtotal", "total"],
        ),  # 15% of 72 = 10.8 -> 10 h still right
        (
            broken(
                "**Contingencia (15%):** 10 h, 625 EUR", "**Contingencia (15%):** 12 h, 750 EUR"
            ),
            ["contingency", "total"],
        ),
        (
            broken("**Total:** 80 h, 5.000 EUR", "**Total:** 82 h, 5.125 EUR"),
            ["total"],
        ),  # ceil(82/45) = 2
        (broken("- Todos los precios excluyen IVA.\n", ""), ["vat_note"]),
        (broken("**2 semanas** con 1,5 FTE", "**3 semanas** con 1,5 FTE"), ["duration"]),
        (broken("- 1 Diseñador UI/UX (0,5 FTE)", "- 1 Diseñador UI/UX (1,0 FTE)"), ["duration"]),
        (broken("| Desarrollo | 40 | 2.500 |", "| Desarrollo | 40 | 2,500 |"), ["number_format"]),
    ],
    ids=[
        "no-title",
        "wrong-section",
        "row-cost",
        "odd-hours",
        "subtotal",
        "contingency",
        "total",
        "no-vat",
        "weeks",
        "team-fte",
        "english-thousands",
    ],
)
def test_each_rule_break_is_detected(text, failed):
    result = evaluate_estimation(text)
    assert result.failed == failed
    assert result.score < 1.0 and len(result.issues) >= 1


def test_english_format_is_still_evaluated_arithmetically():
    text = (
        VALID.replace("1.250", "1,250")
        .replace("2.500", "2,500")
        .replace("4.375", "4,375")
        .replace("5.000", "5,000")
    )
    result = evaluate_estimation(text)
    assert result.failed == ["number_format"]
    assert result.checks["row_costs"] and result.checks["subtotal"] and result.checks["total"]


def test_contingency_tie_accepts_either_even_neighbour():
    # 15% of 70 h is 10.5: nearest even is 10. With a 100 h subtotal, 15% = 15 is a tie (14 or 16).
    text = (
        VALID.replace("| Testing | 10 | 625 |", "| Testing | 40 | 2.500 |")
        .replace("70 h, 4.375", "100 h, 6.250")
        .replace("80 h, 5.000", "116 h, 7.250")
        .replace("**Contingencia (15%):** 10 h, 625 EUR", "**Contingencia (15%):** 16 h, 1.000 EUR")
        .replace("**2 semanas**", "**3 semanas**")
        .replace("(80 h", "(116 h")
    )
    assert evaluate_estimation(text).checks["contingency"] is True
    assert (
        evaluate_estimation(
            text.replace("16 h, 1.000 EUR", "14 h, 875 EUR").replace("116 h, 7.250", "114 h, 7.125")
        ).checks["contingency"]
        is True
    )


def test_missing_totals_section_is_reported_once():
    start, end = VALID.index("### Totales"), VALID.index("### Supuestos")
    result = evaluate_estimation(VALID[:start] + VALID[end:])
    assert result.checks["sections"] is False and result.checks["subtotal"] is False
    for name in ("contingency", "total", "vat_note", "duration"):
        assert result.checks[name] is None
    assert (
        sum("Totales" in i or "subtotal" in i for i in result.issues) == 2
    )  # sections + subtotal line


def test_text_with_only_a_table_is_an_estimation():
    table = VALID[VALID.index("| Tarea") : VALID.index("### Totales")]
    result = evaluate_estimation(table)
    assert result.is_estimation and result.checks["title"] is False


def test_evaluation_makes_no_external_calls(monkeypatch):
    import socket

    def no_network(*args, **kwargs):
        raise AssertionError("network access attempted")

    monkeypatch.setattr(socket, "socket", no_network)
    assert evaluate_estimation(VALID).score == 1.0
