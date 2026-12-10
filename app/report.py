"""HTML reports of the chat's estimations (session 3 extra): one per estimation, and a
comparison of every estimation of a session.

Used only by the Streamlit chat (`streamlit_app.py`); the API never imports this module, so
its dependency, `markdown` (group `ui`), is not installed in the API image. Pure functions:
no LLM call, no network, no file write. The chat offers the result as a browser download.

Reports are self-contained and safe to open: inline CSS only, a Content-Security-Policy that
blocks scripts and remote loads, every value HTML-escaped, raw HTML in the estimation shown as
text, links kept only for http/https/mailto, images replaced by their alt text. They contain
the transcription (collapsed) but never a key or the system prompt.
"""

import re
import xml.etree.ElementTree as ET
from dataclasses import dataclass
from datetime import datetime
from html import escape
from typing import Any

import markdown
from markdown.extensions import Extension
from markdown.treeprocessors import Treeprocessor

SAFE_LINK_SCHEMES = ("http", "https", "mailto")
CSP = "default-src 'none'; style-src 'unsafe-inline'"
MISSING = "—"
# Response cache status (app.services.cache) as shown in the chat and the reports.
CACHE_LABELS = {
    "hit": "acierto",
    "miss": "fallo",
    "bypass": "forzada",
    "disabled": "desactivada",
    "unavailable": "no disponible",
}
NUM_CLASS = ' class="num"'

# Spanish names of the prompt parameters' values; an unknown value is shown as it is.
PARAMETER_LABELS: dict[str, tuple[str, dict[str, str]]] = {
    "project_type": (
        "Tipo de proyecto",
        {
            "mobile_app": "App móvil",
            "web_saas": "SaaS web",
            "internal_tool": "Herramienta interna",
            "data_pipeline": "Pipeline de datos",
            "website": "Web corporativa",
            "ecommerce": "Tienda online",
        },
    ),
    "detail_level": (
        "Nivel de detalle",
        {"summary": "Resumen", "medium": "Intermedio", "detailed": "Detallado"},
    ),
    "output_format": (
        "Formato de salida",
        {
            "phases_table": "Tabla de tareas por fases",
            "line_items": "Lista de partidas",
            "narrative": "Narrativo",
        },
    ),
}


def parameter_label(name: str, value: str | None) -> str:
    """The Spanish name of a prompt parameter's value (the value itself when unknown)."""
    return PARAMETER_LABELS[name][1].get(value, value) if value else MISSING


@dataclass(frozen=True)
class ReportEntry:
    """One estimation as the chat stores it: the turn's transcription, the estimation text
    and the reply's metrics summary (`streamlit_app.estimation_metrics`)."""

    transcription: str
    estimation: str
    metrics: dict[str, Any]


# --------------------------------------------------------------------------- formatting


def es_number(value: float, decimals: int = 0) -> str:
    """Spanish number format: 6847 -> '6.847', 0.012906 (4) -> '0,0129', 8776.5/1000 (1) -> '8,8'."""
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "\0").replace(".", ",").replace("\0", ".")


def _created_at(metrics: dict[str, Any]) -> datetime | None:
    value = metrics.get("created_at")
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None


def _evaluated(metrics: dict[str, Any]) -> bool:
    return bool(metrics.get("evaluate", metrics.get("score") is not None))


def _examples_label(metrics: dict[str, Any]) -> str:
    return "con ejemplos" if metrics.get("use_examples", True) else "sin ejemplos"


def _parameters_cell(metrics: dict[str, Any]) -> str:
    """Project type · detail level · output format, in Spanish (— for reports made before
    session 4, whose metrics have no parameters)."""
    if not any(metrics.get(name) for name in PARAMETER_LABELS):
        return MISSING
    return " · ".join(parameter_label(name, metrics.get(name)) for name in PARAMETER_LABELS)


def _evaluation_label(metrics: dict[str, Any]) -> str:
    return "evaluada" if _evaluated(metrics) else "sin evaluar"


def _total_input(metrics: dict[str, Any]) -> int:
    return (
        metrics["input_tokens"]
        + metrics["cache_read_input_tokens"]
        + metrics["cache_creation_input_tokens"]
    )


def _seconds(ms: float | None) -> str:
    return f"{es_number(ms / 1000, 1)} s" if ms is not None else MISSING


def _cost(usd: float | None) -> str:
    return f"{es_number(usd, 4)} $" if usd is not None else MISSING


def _score(metrics: dict[str, Any]) -> str:
    score = metrics.get("score")
    return es_number(score, 2) if score is not None else MISSING


def _date(moment: datetime | None) -> str:
    return moment.strftime("%d/%m/%Y %H:%M:%S") if moment else MISSING


# Why a provider failed before another answered (LLMUpstreamError.reason), in Spanish.
FALLBACK_REASON_LABELS = {
    "rate_limited": "límite de peticiones",
    "server_error": "error del servidor o sobrecarga",
    "timeout": "tiempo de espera agotado",
    "connection": "error de conexión",
    "quota_exhausted": "sin crédito",
    "auth_error": "error de autenticación",
}


def _fallback_attempts(metrics: dict[str, Any]) -> list[dict[str, str]]:
    attempts = metrics.get("fallback_attempts")
    if attempts:
        return list(attempts)
    if metrics.get("fallback_from_provider"):
        return [
            {
                "provider": metrics["fallback_from_provider"],
                "model": metrics.get("fallback_from_model") or MISSING,
                "reason": metrics.get("fallback_reason") or "",
            }
        ]
    return []


def fallback_note(metrics: dict[str, Any]) -> str | None:
    """ "Respondida por openai · gpt-4o-mini: anthropic · claude-haiku-4-5 no respondió (…)",
    or None when the requested provider answered."""
    attempts = _fallback_attempts(metrics)
    if not attempts:
        return None
    failed = ", ".join(
        f"{a['provider']} · {a['model']} ({FALLBACK_REASON_LABELS.get(a['reason'], a['reason'])})"
        for a in attempts
    )
    verb = "no respondió" if len(attempts) == 1 else "no respondieron"
    return f"Respondida por {metrics.get('provider')} · {metrics.get('model')}: {failed} {verb}"


def cache_label(metrics: dict[str, Any]) -> str:
    """The cache status in Spanish; "—" for estimations stored before the cache existed."""
    return CACHE_LABELS.get(metrics.get("cache_status") or "", MISSING)


def cached_at_local(metrics: dict[str, Any]) -> datetime | None:
    """When a cached estimation was stored (UTC in the metrics), in local time."""
    value = metrics.get("cached_at")
    try:
        return datetime.fromisoformat(value).astimezone() if value else None
    except ValueError:
        return None


# --------------------------------------------------------------------------- file names


def _slug(text: str) -> str:
    """Lowercase ASCII letters, digits, single dots and hyphens only (no '..', no '/')."""
    slug = re.sub(r"[^a-z0-9.]+", "-", text.lower())
    slug = re.sub(r"\.{2,}", "-", slug)
    slug = re.sub(r"-{2,}", "-", slug).strip("-.")
    return slug or "modelo"


def estimation_filename(metrics: dict[str, Any]) -> str:
    """`estimacion-<YYYYMMDD-HHMMSS>-<model>-<con|sin>-ejemplos-<evaluada|sin-evaluar>.html`."""
    moment = _created_at(metrics) or datetime.now()
    examples = "con" if metrics.get("use_examples", True) else "sin"
    evaluation = "evaluada" if _evaluated(metrics) else "sin-evaluar"
    return (
        f"estimacion-{moment:%Y%m%d-%H%M%S}-{_slug(str(metrics.get('model', '')))}-"
        f"{examples}-ejemplos-{evaluation}.html"
    )


def comparison_filename(count: int, generated_at: datetime) -> str:
    """`comparativa-<YYYYMMDD-HHMMSS>-<N>-estimaciones.html`."""
    return f"comparativa-{generated_at:%Y%m%d-%H%M%S}-{count}-estimaciones.html"


# --------------------------------------------------------------------------- markdown


class _SafeLinksAndImages(Treeprocessor):
    """Keep links only for safe schemes and replace images by their alt text."""

    def run(self, root: ET.Element) -> None:
        for element in root.iter():
            if element.tag == "a":
                href = (element.get("href") or "").strip()
                scheme = href.split(":", 1)[0].lower() if ":" in href else ""
                if scheme not in SAFE_LINK_SCHEMES:
                    element.tag = "span"
                    element.attrib.clear()
                else:
                    title = element.get("title")
                    element.attrib.clear()
                    element.set("href", href)
                    element.set("rel", "noopener noreferrer")
                    if title:
                        element.set("title", title)
            elif element.tag == "img":
                alt = element.get("alt") or ""
                element.tag = "span"
                element.attrib.clear()
                element.text = alt


class _SafeMarkdown(Extension):
    """Raw HTML is not rendered (Python-Markdown then escapes it as text)."""

    def extendMarkdown(self, md: markdown.Markdown) -> None:  # library API name
        md.preprocessors.deregister("html_block")
        md.inlinePatterns.deregister("html")
        # After "inline" (20), which builds the links and images.
        md.treeprocessors.register(_SafeLinksAndImages(md), "safe_links_and_images", 1)


def render_markdown(text: str) -> str:
    """Render the estimation's Markdown (tables included) to safe HTML."""
    md = markdown.Markdown(extensions=["tables", "sane_lists", "fenced_code", _SafeMarkdown()])
    return md.convert(text)


# --------------------------------------------------------------------------- html

STYLE = """
:root { color-scheme: light; }
* { box-sizing: border-box; }
body {
  margin: 0; padding: 2rem 1rem 4rem; background: #f6f7f9; color: #1d2330;
  font: 15px/1.55 system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial,
    sans-serif;
}
main { max-width: 60rem; margin: 0 auto; }
header.page { margin-bottom: 1.5rem; }
h1 { font-size: 1.6rem; margin: 0 0 .25rem; }
h2 { font-size: 1.3rem; margin: 0 0 .25rem; }
h3 { font-size: 1.1rem; }
.meta { color: #5a6272; margin: 0; }
section.estimation {
  background: #fff; border: 1px solid #dde1e7; border-radius: 8px;
  padding: 1.25rem 1.5rem; margin: 0 0 1.5rem;
}
.tags { margin: .5rem 0 1rem; }
.tag {
  display: inline-block; padding: .1rem .55rem; margin: 0 .3rem .3rem 0; border-radius: 999px;
  background: #eef1f5; border: 1px solid #dde1e7; font-size: .85rem;
}
dl.metrics {
  display: grid; grid-template-columns: repeat(auto-fill, minmax(11rem, 1fr));
  gap: .5rem 1rem; margin: 0 0 1rem; padding: .75rem 1rem;
  background: #f6f7f9; border-radius: 6px;
}
dl.metrics div { min-width: 0; }
dt { font-size: .8rem; color: #5a6272; }
dd { margin: 0; font-weight: 600; font-variant-numeric: tabular-nums; }
.note { color: #5a6272; font-size: .9rem; margin: 0 0 1rem; }
.estimation-body { border-top: 1px solid #dde1e7; padding-top: .75rem; overflow-x: auto; }
table { border-collapse: collapse; margin: .75rem 0; font-variant-numeric: tabular-nums; }
th, td { border: 1px solid #cfd5dd; padding: .3rem .6rem; text-align: left; vertical-align: top; }
th { background: #eef1f5; }
table.summary { width: 100%; background: #fff; font-size: .9rem; }
table.summary td.num, table.summary th.num { text-align: right; }
pre, code { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
pre { white-space: pre-wrap; overflow-wrap: anywhere; }
details { margin-top: 1rem; border: 1px solid #dde1e7; border-radius: 6px; padding: .5rem .75rem; }
summary { cursor: pointer; font-weight: 600; }
details pre { margin: .75rem 0 0; font-size: .85rem; }
footer { color: #5a6272; font-size: .8rem; margin-top: 2rem; }
@media print {
  body { background: #fff; padding: 0; }
  section.estimation { border: none; padding: 0; page-break-inside: auto; }
  dl.metrics, th, .tag { background: none; }
  a { color: inherit; }
}
"""


def _page(title: str, body: str) -> str:
    return (
        "<!DOCTYPE html>\n"
        '<html lang="es">\n<head>\n<meta charset="utf-8">\n'
        f'<meta http-equiv="Content-Security-Policy" content="{CSP}">\n'
        '<meta name="viewport" content="width=device-width, initial-scale=1">\n'
        f"<title>{escape(title)}</title>\n<style>{STYLE}</style>\n</head>\n<body>\n<main>\n"
        f"{body}\n"
        "<footer>Generado por el estimador de software (CAG). El informe incluye la "
        "transcripción de la reunión: compártelo con cuidado.</footer>\n"
        "</main>\n</body>\n</html>\n"
    )


def _metric(label: str, value: str) -> str:
    return f"<div><dt>{escape(label)}</dt><dd>{escape(value)}</dd></div>"


def _section(entry: ReportEntry, *, heading: str, level: int, anchor: str | None = None) -> str:
    """One estimation: options, metrics, rendered estimation and collapsed transcription."""
    m = entry.metrics
    attempts = _fallback_attempts(m)
    fallback_tags = []
    if attempts:
        first = attempts[0]
        reason = FALLBACK_REASON_LABELS.get(first["reason"], first["reason"])
        fallback_tags.append(f"respaldo de {first['provider']} · {first['model']} ({reason})")
    tags = "".join(
        f'<span class="tag">{escape(text)}</span>'
        for text in filter(
            None,
            (
                str(m.get("provider", MISSING)),
                str(m.get("model", MISSING)),
                f"prompt {m['prompt_version']}" if m.get("prompt_version") else None,
                *(parameter_label(name, m.get(name)) for name in PARAMETER_LABELS if m.get(name)),
                _examples_label(m),
                _evaluation_label(m),
                f"caché: {cache_label(m)}",
                *fallback_tags,
            ),
        )
    )
    metrics = "".join(
        [
            _metric("Tokens de entrada", es_number(_total_input(m))),
            _metric("Sin caché", es_number(m["input_tokens"])),
            _metric("Leídos de caché", es_number(m["cache_read_input_tokens"])),
            _metric("Escritos en caché", es_number(m["cache_creation_input_tokens"])),
            _metric("Tokens de salida", es_number(m["output_tokens"])),
            _metric("Coste", _cost(m.get("estimated_cost_usd"))),
            _metric("Tiempo de respuesta", _seconds(m.get("llm_duration_ms"))),
            _metric("Primer fragmento", _seconds(m.get("first_token_ms"))),
            _metric("Evaluación", _score(m) if _evaluated(m) else "Sin evaluar"),
        ]
    )
    if m.get("cache_status") == "hit":
        metrics += _metric("Ahorrado (caché)", _cost(m.get("saved_cost_usd")))
        metrics += _metric("Guardada en caché", _date(cached_at_local(m)))
    failed = m.get("failed_checks") or []
    failed_note = (
        f'<p class="note">Comprobaciones fallidas: {escape(", ".join(failed))}</p>'
        if failed
        else ""
    )
    anchor_attr = f' id="{escape(anchor)}"' if anchor else ""
    return (
        f'<section class="estimation"{anchor_attr}>\n'
        f"<h{level}>{escape(heading)}</h{level}>\n"
        f'<p class="meta">{escape(_date(_created_at(m)))}</p>\n'
        f'<div class="tags">{tags}</div>\n'
        f'<dl class="metrics">{metrics}</dl>\n{failed_note}'
        f'<div class="estimation-body">\n{render_markdown(entry.estimation)}\n</div>\n'
        "<details>\n<summary>Transcripción de la reunión "
        f"({es_number(len(entry.transcription))} caracteres)</summary>\n"
        f"<pre>{escape(entry.transcription)}</pre>\n</details>\n"
        "</section>"
    )


def estimation_report(entry: ReportEntry) -> str:
    """The HTML report of one estimation."""
    m = entry.metrics
    title = f"Estimación de software · {m.get('model', MISSING)} · {_date(_created_at(m))}"
    return _page(title, _section(entry, heading="Estimación de software", level=1))


def comparison_report(
    entries: list[ReportEntry], *, skipped: int = 0, generated_at: datetime
) -> str:
    """The HTML comparison of every estimation of a session, in conversation order."""
    labels: dict[str, str] = {}
    for entry in entries:
        labels.setdefault(entry.transcription, f"T{len(labels) + 1}")

    rows = []
    for number, entry in enumerate(entries, start=1):
        m = entry.metrics
        moment = _created_at(m)
        provider_cell = str(m.get("provider", MISSING))
        if _fallback_attempts(m):
            provider_cell += " (respaldo)"
        cells = [
            f'<td class="num"><a href="#estimacion-{number}">{number}</a></td>',
            f"<td>{escape(moment.strftime('%H:%M:%S') if moment else MISSING)}</td>",
            f"<td>{escape(labels[entry.transcription])}</td>",
            f"<td>{escape(provider_cell)}</td>",
            f"<td>{escape(str(m.get('model', MISSING)))}</td>",
            f"<td>{escape(_parameters_cell(m))}</td>",
            f"<td>{'sí' if m.get('use_examples', True) else 'no'}</td>",
            f"<td>{'sí' if _evaluated(m) else 'no'}</td>",
            f"<td>{escape(cache_label(m))}</td>",
            f'<td class="num">{es_number(_total_input(m))}</td>',
            f'<td class="num">{es_number(m["output_tokens"])}</td>',
            f'<td class="num">{escape(_cost(m.get("estimated_cost_usd")))}</td>',
            f'<td class="num">{escape(_seconds(m.get("llm_duration_ms")))}</td>',
            f'<td class="num">{escape(_score(m))}</td>',
        ]
        rows.append(f"<tr>{''.join(cells)}</tr>")
    headers = [
        ("Nº", True),
        ("Hora", False),
        ("Transcripción", False),
        ("Proveedor", False),
        ("Modelo", False),
        ("Parámetros", False),
        ("Ejemplos", False),
        ("Evaluada", False),
        ("Caché", False),
        ("Tokens de entrada", True),
        ("Tokens de salida", True),
        ("Coste", True),
        ("Tiempo", True),
        ("Puntuación", True),
    ]
    head = "".join(
        f"<th{NUM_CLASS if numeric else ''}>{escape(text)}</th>" for text, numeric in headers
    )

    count = len(entries)
    summary = f"{count} {'estimación' if count == 1 else 'estimaciones'}"
    if skipped:
        summary += (
            f" · {skipped} {'turno' if skipped == 1 else 'turnos'} sin estimación "
            f"{'excluido' if skipped == 1 else 'excluidos'}"
        )
    distinct = len(labels)
    summary += f" · {distinct} {'transcripción distinta' if distinct == 1 else 'transcripciones distintas'}"

    sections = "\n".join(
        _section(
            entry,
            heading=f"{number}. {labels[entry.transcription]} · {entry.metrics.get('model', MISSING)}",
            level=2,
            anchor=f"estimacion-{number}",
        )
        for number, entry in enumerate(entries, start=1)
    )
    body = (
        '<header class="page">\n<h1>Comparativa de estimaciones</h1>\n'
        f'<p class="meta">Generada el {escape(_date(generated_at))} · {escape(summary)}</p>\n'
        "</header>\n"
        '<p class="note">Las filas con la misma etiqueta de transcripción (T1, T2…) estiman '
        "el mismo texto con distintas opciones.</p>\n"
        f'<table class="summary">\n<thead><tr>{head}</tr></thead>\n'
        f"<tbody>\n{chr(10).join(rows)}\n</tbody>\n</table>\n"
        f"{sections}"
    )
    return _page(f"Comparativa de estimaciones · {_date(generated_at)}", body)
