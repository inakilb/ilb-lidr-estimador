"""HTML reports of the chat (spec: estimation-report): content, file names, comparison and
safety. Pure functions, no Streamlit."""

import re
from datetime import datetime
from html.parser import HTMLParser

import pytest

from app.report import (
    CSP,
    ReportEntry,
    comparison_filename,
    comparison_report,
    es_number,
    estimation_filename,
    estimation_report,
    render_markdown,
)

TRANSCRIPTION = (
    "Reunión con la clínica dental: quieren una web con reserva de citas online y un panel "
    "para la recepcionista."
)
OTHER_TRANSCRIPTION = "Reunión con la academia: app móvil con horarios, material y pagos."
ESTIMATION = """## Estimación: Web de citas

### Desglose de tareas

| Tarea | Horas | Coste |
|-------|-------|-------|
| Reservas | 40 | 2.000 € |

**Total: 2.000 €**
"""


def metrics(**overrides) -> dict:
    values = {
        "provider": "anthropic",
        "model": "claude-haiku-4-5",
        "input_tokens": 111,
        "cache_read_input_tokens": 6736,
        "cache_creation_input_tokens": 0,
        "output_tokens": 850,
        "estimated_cost_usd": 0.012906,
        "llm_duration_ms": 8776.0,
        "first_token_ms": 912.0,
        "use_examples": True,
        "evaluate": True,
        "created_at": "2026-12-01T15:30:12+01:00",
        "score": 0.91,
        "failed_checks": ["vat"],
    }
    values.update(overrides)
    return values


def entry(transcription=TRANSCRIPTION, estimation=ESTIMATION, **overrides) -> ReportEntry:
    return ReportEntry(transcription, estimation, metrics(**overrides))


class Elements(HTMLParser):
    """Collect start tags with their attributes."""

    def __init__(self, html: str):
        super().__init__()
        self.tags: list[tuple[str, dict]] = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))

    def named(self, tag: str) -> list[dict]:
        return [attrs for name, attrs in self.tags if name == tag]


# --------------------------------------------------------------------------- formatting


@pytest.mark.parametrize(
    ("value", "decimals", "expected"),
    [
        (6847, 0, "6.847"),
        (0.012906, 4, "0,0129"),
        (8.7765, 1, "8,8"),
        (1234567.5, 1, "1.234.567,5"),
    ],
)
def test_es_number(value, decimals, expected):
    assert es_number(value, decimals) == expected


# --------------------------------------------------------------------------- per estimation


def test_estimation_report_content():
    html = estimation_report(entry())
    assert html.startswith("<!DOCTYPE html>")
    assert '<html lang="es">' in html
    assert "01/12/2026 15:30:12" in html
    for text in ("anthropic", "claude-haiku-4-5", "con ejemplos", "evaluada"):
        assert f'<span class="tag">{text}</span>' in html
    for value in ("6.847", "111", "6.736", "850", "0,0129 $", "8,8 s", "0,9 s", "0,91"):
        assert f"<dd>{value}</dd>" in html
    assert "Comprobaciones fallidas: vat" in html
    # The Markdown table is rendered as an HTML table.
    assert "<table>" in html and "<td>Reservas</td>" in html
    assert "<strong>Total: 2.000 €</strong>" in html
    # The transcription comes last, in a closed <details>.
    assert re.search(r"<details>\s*<summary>Transcripción de la reunión", html)
    assert "<details open" not in html
    assert html.index("<td>Reservas</td>") < html.index(TRANSCRIPTION)


def test_estimation_report_not_evaluated():
    html = estimation_report(entry(evaluate=False, score=None, failed_checks=None))
    assert "<dd>Sin evaluar</dd>" in html
    assert '<span class="tag">sin evaluar</span>' in html
    assert "Comprobaciones fallidas" not in html


def test_missing_values_shown_as_dash():
    html = estimation_report(entry(estimated_cost_usd=None, first_token_ms=None))
    assert "<dt>Coste</dt><dd>—</dd>" in html
    assert "<dt>Primer fragmento</dt><dd>—</dd>" in html


# --------------------------------------------------------------------------- file names


def test_estimation_filename():
    name = estimation_filename(metrics(evaluate=False, score=None))
    assert name == "estimacion-20261201-153012-claude-haiku-4-5-con-ejemplos-sin-evaluar.html"
    name = estimation_filename(metrics(use_examples=False, model="gpt-6-luna"))
    assert name == "estimacion-20261201-153012-gpt-6-luna-sin-ejemplos-evaluada.html"


def test_comparison_filename():
    name = comparison_filename(3, datetime(2026, 12, 1, 16, 0, 0))
    assert name == "comparativa-20261201-160000-3-estimaciones.html"


def test_filenames_are_safe():
    name = estimation_filename(metrics(model="Mi Modelo/../ñ v2"))
    assert re.fullmatch(r"[a-z0-9.-]+", name), name
    assert "/" not in name and ".." not in name.removesuffix(".html")


# --------------------------------------------------------------------------- comparison


def test_comparison_labels_and_rows():
    entries = [
        entry(),
        entry(OTHER_TRANSCRIPTION, model="claude-haiku-5-5"),
        entry(use_examples=False),
    ]
    html = comparison_report(entries, generated_at=datetime(2026, 12, 1, 16, 0, 0))
    rows = re.findall(r"<tr>(.*?)</tr>", html.split("<tbody>")[1].split("</tbody>")[0])
    assert len(rows) == 3
    labels = [re.findall(r"<td>(T\d+)</td>", row)[0] for row in rows]
    assert labels == ["T1", "T2", "T1"]
    examples = [re.findall(r"<td>(sí|no)</td>", row)[0] for row in rows]
    assert examples == ["sí", "sí", "no"]
    # Each row links to its section.
    for number in (1, 2, 3):
        assert f'href="#estimacion-{number}"' in html
        assert f'id="estimacion-{number}"' in html
    assert "3 estimaciones" in html and "2 transcripciones distintas" in html
    assert "Generada el 01/12/2026 16:00:00" in html


def test_comparison_counts_skipped_turns():
    html = comparison_report([entry(), entry()], skipped=1, generated_at=datetime.now())
    assert "2 estimaciones · 1 turno sin estimación excluido" in html
    html = comparison_report([entry()], skipped=0, generated_at=datetime.now())
    assert "excluido" not in html and "1 estimación" in html


# --------------------------------------------------------------------------- safety


def test_transcription_is_escaped():
    html = estimation_report(entry("<script>alert(1)</script> " + TRANSCRIPTION))
    assert "&lt;script&gt;alert(1)&lt;/script&gt;" in html
    assert not Elements(html).named("script")


@pytest.mark.parametrize(
    "link",
    ["javascript:alert(1)", "JavaScript:alert(1)", " javascript:alert(1)", "data:text/html,x"],
)
def test_unsafe_links_become_text(link):
    html = render_markdown(f"[clic]({link})")
    assert not Elements(html).named("a")
    assert "clic" in html and "javascript" not in html.lower()


def test_safe_links_are_kept():
    html = render_markdown("[web](https://example.com) y [correo](mailto:a@example.com)")
    hrefs = [a["href"] for a in Elements(html).named("a")]
    assert hrefs == ["https://example.com", "mailto:a@example.com"]


def test_raw_html_and_images_in_the_estimation():
    estimation = (
        "<img src=x onerror=alert(1)>\n\n"
        "<div onclick='x'>bloque</div>\n\n"
        "Texto con <b>negrita</b> y ![logo](https://example.com/logo.png)\n"
    )
    html = estimation_report(entry(estimation=estimation))
    parsed = Elements(html)
    assert not parsed.named("img")
    assert not parsed.named("b")
    assert not any(name == "div" and "onclick" in attrs for name, attrs in parsed.tags)
    assert not any(key.startswith("on") for _, attrs in parsed.tags for key in attrs)
    assert "&lt;img src=x onerror=alert(1)&gt;" in html
    assert "logo" in html


def test_policy_and_no_external_resources():
    for html in (
        estimation_report(entry()),
        comparison_report([entry()], generated_at=datetime.now()),
    ):
        head = html.split("</head>")[0]
        assert f'<meta http-equiv="Content-Security-Policy" content="{CSP}">' in head
        parsed = Elements(html)
        assert not parsed.named("script") and not parsed.named("link")
        assert not any("src" in attrs for _, attrs in parsed.tags)


def test_metrics_values_are_escaped():
    html = estimation_report(entry(model="<b>x</b>", failed_checks=["<i>y</i>"]))
    assert "&lt;b&gt;x&lt;/b&gt;" in html and "&lt;i&gt;y&lt;/i&gt;" in html
    assert not Elements(html).named("b") and not Elements(html).named("i")


def test_comparison_shows_the_provider():
    entries = [entry(), entry(provider="openai", model="gpt-4o-mini")]
    html = comparison_report(entries, generated_at=datetime.now())
    assert "<th>Proveedor</th>" in html
    rows = re.findall(r"<tr>(.*?)</tr>", html.split("<tbody>")[1].split("</tbody>")[0])
    assert [re.findall(r"<td>(T\d+)</td>", row)[0] for row in rows] == ["T1", "T1"]
    assert "<td>anthropic</td><td>claude-haiku-4-5</td>" in rows[0]
    assert "<td>openai</td><td>gpt-4o-mini</td>" in rows[1]


def test_cache_status_in_reports():
    miss = entry(cache_status="miss")
    hit = entry(
        cache_status="hit",
        input_tokens=0,
        output_tokens=0,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
        estimated_cost_usd=0.0,
        llm_duration_ms=None,
        saved_cost_usd=0.012906,
        cached_at="2026-12-01T14:30:12+00:00",
    )
    single = estimation_report(hit)
    assert '<span class="tag">caché: acierto</span>' in single
    assert "<dt>Ahorrado (caché)</dt><dd>0,0129 $</dd>" in single
    assert "<dt>Guardada en caché</dt>" in single

    html = comparison_report([miss, hit], generated_at=datetime.now())
    assert "<th>Caché</th>" in html
    rows = re.findall(r"<tr>(.*?)</tr>", html.split("<tbody>")[1].split("</tbody>")[0])
    assert "<td>fallo</td>" in rows[0] and "<td>acierto</td>" in rows[1]
    assert '<td class="num">0,0000 $</td>' in rows[1]


def test_reports_of_entries_without_cache_status():
    html = comparison_report([entry()], generated_at=datetime.now())
    assert "<td>—</td>" in html


def test_fallback_in_reports():
    fallback = entry(
        provider="openai",
        model="gpt-4o-mini",
        fallback_from_provider="anthropic",
        fallback_from_model="claude-haiku-4-5",
        fallback_reason="server_error",
        fallback_attempts=[
            {"provider": "anthropic", "model": "claude-haiku-4-5", "reason": "server_error"}
        ],
    )
    single = estimation_report(fallback)
    assert (
        '<span class="tag">respaldo de anthropic · claude-haiku-4-5 '
        "(error del servidor o sobrecarga)</span>" in single
    )
    html = comparison_report([entry(), fallback], generated_at=datetime.now())
    rows = re.findall(r"<tr>(.*?)</tr>", html.split("<tbody>")[1].split("</tbody>")[0])
    assert [re.findall(r"<td>(T\d+)</td>", row)[0] for row in rows] == ["T1", "T1"]
    assert "<td>anthropic</td>" in rows[0]
    assert "<td>openai (respaldo)</td>" in rows[1]


def test_fallback_note():
    from app.report import fallback_note

    assert fallback_note({"provider": "anthropic", "model": "m"}) is None
    note = fallback_note(
        {
            "provider": "openai",
            "model": "gpt-4o-mini",
            "fallback_attempts": [
                {"provider": "anthropic", "model": "claude-haiku-4-5", "reason": "auth_error"}
            ],
        }
    )
    assert note == (
        "Respondida por openai · gpt-4o-mini: anthropic · claude-haiku-4-5 "
        "(error de autenticación) no respondió"
    )


# --------------------------------------------------------------------------- prompt parameters

GENERATED_AT = datetime(2026, 12, 10, 12, 0, 0)
PARAMETERS = {
    "prompt_version": "v2",
    "project_type": "ecommerce",
    "detail_level": "summary",
    "output_format": "narrative",
}


def test_report_shows_the_prompt_parameters():
    html = estimation_report(entry(**PARAMETERS))
    for label in ("prompt v2", "Tienda online", "Resumen", "Narrativo"):
        assert label in html


def test_comparison_has_a_parameters_column():
    table = entry(**{**PARAMETERS, "output_format": "phases_table", "detail_level": "detailed"})
    prose = entry(**PARAMETERS)
    html = comparison_report([table, prose], generated_at=GENERATED_AT)
    assert "<th>Parámetros</th>" in html
    assert "Tienda online · Detallado · Tabla de tareas por fases" in html
    assert "Tienda online · Resumen · Narrativo" in html


def test_reports_without_parameters_show_a_dash():
    html = comparison_report([entry()], generated_at=GENERATED_AT)
    assert "<th>Parámetros</th>" in html and "prompt v" not in html
