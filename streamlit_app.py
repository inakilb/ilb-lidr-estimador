"""Streamlit chat for the CAG estimator: paste a meeting transcription, get an estimation.

Run from the repository root with `uv run streamlit run streamlit_app.py`.

Each message is one transcription and gets one independent estimation, streamed in process
by `app.services.llm_service.stream_estimation()`, with the same system prompt (role +
`ESTIMATION_EXAMPLES`) and request as `POST /api/v1/estimate`. Earlier turns are never sent to
the LLM: `st.session_state` only keeps the conversation on screen. Keys come from `.env`
through `app.config.get_settings()`, as for the API.

The sidebar shows the metrics of the latest estimation (stored with each reply as
`reply["metrics"]`), the request options (model, examples, evaluation) used for the next
message, the session section (comparison report, clear history), the system prompt and the CAG
examples. Each estimation can be downloaded as an HTML report (`app.report`), built in memory:
nothing is stored on the server.
"""

from collections.abc import Iterator
from datetime import datetime
from typing import Any

import streamlit as st
from pydantic import ValidationError

from app import model_catalog
from app.config import Settings, describe_config_error, get_settings
from app.context.examples import ESTIMATION_EXAMPLES
from app.logging_config import configure_logging, get_logger
from app.report import (
    ReportEntry,
    cache_label,
    cached_at_local,
    comparison_filename,
    comparison_report,
    es_number,
    estimation_filename,
    estimation_report,
    fallback_note,
)
from app.schemas.estimation import (
    MAX_TRANSCRIPTION_CHARS,
    MIN_TRANSCRIPTION_CHARS,
    EstimationRequest,
)
from app.services.llm_service import (
    PROVIDERS,
    EstimationResult,
    EstimationStream,
    IncompleteEstimationError,
    LLMServiceError,
    LLMUpstreamError,
    ProviderNotConfiguredError,
    UnsupportedModelError,
    UnsupportedProviderError,
    available_providers,
    build_system_prompt,
    default_model,
    fallback_order,
    stream_estimation,
)

log = get_logger("app.streamlit_app")

TITLE = "Estimador de software (CAG)"
DESCRIPTION = (
    "Pega la transcripción (o el resumen) de una reunión con el cliente y recibirás una "
    "estimación de software: desglose de tareas con horas y costes, total, equipo y duración. "
    "Cada mensaje es una estimación independiente: el modelo no ve los mensajes anteriores."
)
INPUT_PLACEHOLDER = "Pega aquí la transcripción de la reunión…"
PARTIAL_DISCARDED = "Se ha descartado la estimación parcial."
NO_ESTIMATION_YET = "Todavía no hay ninguna estimación."
LATEST_FAILED = (
    "La última llamada no produjo una estimación; se muestran las métricas de la anterior."
)
INTERRUPTED = (
    "Estimación interrumpida: se envió otro mensaje (o se recargó la página) antes de que "
    "terminara. Vuelve a enviar la transcripción si la necesitas."
)
EXAMPLES_NOT_SENT = "Con las opciones actuales, los ejemplos no se envían al modelo."

# An assistant reply: {"role": "assistant", "kind": ..., "content": str}, plus "metrics"
# (see `estimation_metrics`) on estimations; kind: "estimation", "invalid" (warning), "error".
Message = dict[str, Any]
# A conversation turn: {"transcription": str, "reply": Message | None}. `reply` stays None
# while the turn is being answered, and is set by the run that answers it, whenever it ends.
Turn = dict[str, Any]
# The request options chosen in the sidebar: {"provider": str | None, "model": str | None,
# "use_examples": bool, "evaluate": bool}; provider and model are None when the settings are
# invalid (the call then fails anyway).
Options = dict[str, Any]
DEFAULT_OPTIONS: Options = {
    "provider": None,
    "model": None,
    "use_examples": True,
    "evaluate": True,
    "use_cache": True,
}


# --------------------------------------------------------------------------- logic


def estimation_metrics(result: EstimationResult, created_at: datetime) -> dict[str, Any]:
    """The summary of a call stored with its reply: what the sidebar shows and the reports
    reuse. Plain values only (JSON-serialisable); no transcription, estimation text or key.
    `created_at` is when the message was sent (local time, with offset)."""
    evaluation = result.evaluation
    return {
        "provider": result.provider,
        "model": result.model,
        "input_tokens": result.input_tokens,
        "cache_read_input_tokens": result.cache_read_input_tokens,
        "cache_creation_input_tokens": result.cache_creation_input_tokens,
        "output_tokens": result.output_tokens,
        "estimated_cost_usd": result.estimated_cost_usd,
        "llm_duration_ms": result.llm_duration_ms,
        "first_token_ms": result.first_token_ms,
        "use_examples": result.use_examples,
        # The service attaches an evaluation exactly when the request asked for one.
        "evaluate": evaluation is not None,
        "created_at": created_at.isoformat(timespec="seconds"),
        "score": evaluation.score if evaluation else None,
        "failed_checks": list(evaluation.failed) if evaluation else None,
        # Response cache: on a hit this request cost nothing; the saved call is recorded.
        "cache_status": result.cache_status,
        "cached_at": result.cache_saved.cached_at if result.cache_saved else None,
        "saved_cost_usd": result.cache_saved.estimated_cost_usd if result.cache_saved else None,
        # Fallback (LLM_PROVIDERS): what was requested and what failed; provider and model above
        # are the ones that answered.
        "fallback_from_provider": result.fallback.requested_provider if result.fallback else None,
        "fallback_from_model": result.fallback.requested_model if result.fallback else None,
        "fallback_reason": result.fallback.reason if result.fallback else None,
        "fallback_attempts": (
            [
                {"provider": a.provider, "model": a.model, "reason": a.reason}
                for a in result.fallback.attempts
            ]
            if result.fallback
            else None
        ),
    }


def model_choices(settings: Settings, provider: str | None = None) -> list[str]:
    """The models offered in the sidebar for `provider` (default: the configured one): its
    default model first (LLM_MODEL for the configured provider, even if it is not in the
    catalog), then its other catalog models."""
    provider = provider or settings.llm_provider
    first = default_model(settings, provider)
    catalog = sorted(
        name for name, info in model_catalog.MODELS.items() if info.provider == provider
    )
    return [first, *(name for name in catalog if name != first)]


def report_entries(turns: list[Turn]) -> tuple[list[ReportEntry], int]:
    """The turns that produced an estimation, as report entries, and how many did not."""
    entries = []
    for turn in turns:
        reply = turn["reply"]
        if reply and reply.get("metrics"):
            entries.append(ReportEntry(turn["transcription"], reply["content"], reply["metrics"]))
    return entries, len(turns) - len(entries)


def latest_metrics(turns: list[Turn]) -> tuple[dict[str, Any] | None, bool]:
    """The metrics of the latest turn that produced an estimation, and whether a later turn
    (the latest one) did not produce one (error, invalid input or interruption)."""
    for index in range(len(turns) - 1, -1, -1):
        reply = turns[index]["reply"]
        if reply and reply.get("metrics"):
            return reply["metrics"], index < len(turns) - 1
    return None, bool(turns)


def validate_transcription(text: str) -> str | None:
    """Check the text with the endpoint's request schema; return an error message or None."""
    try:
        EstimationRequest(transcription=text)
    except ValidationError:
        if len(text) > MAX_TRANSCRIPTION_CHARS:
            return (
                f"La transcripción es demasiado larga: el máximo son "
                f"{es_number(MAX_TRANSCRIPTION_CHARS)} caracteres y tiene "
                f"{es_number(len(text))}."
            )
        return (
            f"La transcripción debe tener al menos {MIN_TRANSCRIPTION_CHARS} caracteres "
            f"(sin contar los espacios del principio y del final); tiene {len(text.strip())}. "
            "Pega la transcripción completa de la reunión."
        )
    return None


def _error_message(error: LLMServiceError) -> str:
    """A short Spanish explanation plus the service's message (safe: no key, no text)."""
    if isinstance(error, LLMUpstreamError):
        if error.retryable:
            intro = "El proveedor del LLM no está disponible ahora mismo. Vuelve a intentarlo."
        else:
            intro = "Error del proveedor del LLM."
    elif isinstance(error, IncompleteEstimationError):
        intro = "El modelo no devolvió una estimación completa."
    elif isinstance(
        error, (UnsupportedProviderError, UnsupportedModelError, ProviderNotConfiguredError)
    ):
        intro = "Configuración no soportada."
    else:
        intro = "No se pudo generar la estimación."
    return f"{intro}\n\nDetalle: {error}"


@st.cache_resource
def _configure_logging_once(app_env: str, log_level: str) -> bool:
    """Streamlit reruns the script on every interaction: configure logging once per process."""
    configure_logging(app_env, log_level)
    return True


def _load_settings() -> Settings:
    """Read and validate the settings (from `.env` / environment) and set up logging."""
    settings = get_settings()
    _configure_logging_once(settings.app_env, settings.log_level)
    return settings


def stream_reply(
    text: str, options: Options | None = None, created_at: datetime | None = None
) -> Message:
    """Stream the estimation of one transcription, with the sidebar options, into the current
    assistant message.

    Returns the message to store: the final estimation, or the error (partial text, if any,
    is discarded). The stream is always closed when this returns or is interrupted (a new
    message makes Streamlit stop the run), so an abandoned estimation stops at once and is
    logged as cancelled by the service.
    """
    try:
        settings = _load_settings()
    except ValidationError as e:
        log.warning("ui_estimation_failed", error_type="InvalidConfiguration")
        message = f"Configuración no válida (revisa `.env`): {describe_config_error(e)}"
        st.error(message)
        return _assistant("error", message)

    shown: list[str] = []

    def deltas(stream: EstimationStream) -> Iterator[str]:
        for delta in stream:
            shown.append(delta)
            yield delta

    options = {**DEFAULT_OPTIONS, **(options or {})}
    created_at = created_at or datetime.now().astimezone()
    stream: EstimationStream | None = None
    try:
        stream = stream_estimation(
            text,
            settings,
            provider=options["provider"],
            model=options["model"],
            use_examples=options["use_examples"],
            evaluate=options["evaluate"],
            use_cache=options["use_cache"],
        )
        st.write_stream(deltas(stream))
    except LLMServiceError as e:
        # The service has already logged the details of the call.
        log.warning("ui_estimation_failed", error_type=type(e).__name__, partial=bool(shown))
        message = _error_message(e)
        if shown:
            message = f"{message}\n\n{PARTIAL_DISCARDED}"
        st.error(message)
        return _assistant("error", message)
    finally:
        if stream is not None:
            stream.close()
    result = stream.result
    assert result is not None  # the iteration ended normally
    return {
        **_assistant("estimation", result.estimation),
        "metrics": estimation_metrics(result, created_at),
    }


def _assistant(kind: str, content: str) -> Message:
    return {"role": "assistant", "kind": kind, "content": content}


# --------------------------------------------------------------------------- page


def _report_button(transcription: str, reply: Message, index: int) -> None:
    """The download button of one estimation's HTML report (built now, in memory)."""
    entry = ReportEntry(transcription, reply["content"], reply["metrics"])
    st.download_button(
        "Descargar informe",
        data=estimation_report(entry),
        file_name=estimation_filename(reply["metrics"]),
        mime="text/html",
        key=f"report-{index}",
        on_click="ignore",
        icon=":material/download:",
    )


def _reply_footer(transcription: str, reply: Message, index: int) -> None:
    """Under an estimation: the "from cache" note on a hit, and the report download."""
    metrics = reply.get("metrics")
    if not metrics:
        return
    note = fallback_note(metrics)
    if note:
        st.caption(f"{note}.")
    if metrics.get("cache_status") == "hit":
        stored = cached_at_local(metrics)
        when = f" · guardada el {stored:%d/%m/%Y %H:%M}" if stored else ""
        st.caption(f"Desde caché{when}: sin llamada al LLM.")
    _report_button(transcription, reply, index)


def _render_reply(message: Message, transcription: str | None = None, index: int = 0) -> None:
    with st.chat_message("assistant"):
        if message["kind"] == "error":
            st.error(message["content"])
        elif message["kind"] == "invalid":
            st.warning(message["content"])
        else:
            st.markdown(message["content"])
            if transcription is not None:
                _reply_footer(transcription, message, index)


def _render_turn(turn: Turn, index: int) -> None:
    """Redraw a past turn. A turn with no reply was interrupted: with Streamlit's fast reruns,
    a new message stops the old run, which only stops at its next Streamlit call, in its own
    thread, while this new run is already drawing the history. So the note is shown here
    rather than left to the old run (which still records a reply when it stops)."""
    with st.chat_message("user"):
        st.markdown(turn["transcription"])
    _render_reply(turn["reply"] or _assistant("invalid", INTERRUPTED), turn["transcription"], index)


def _options_caption(metrics: dict[str, Any]) -> str:
    examples = "Con ejemplos" if metrics.get("use_examples", True) else "Sin ejemplos"
    evaluated = metrics.get("evaluate", metrics.get("score") is not None)
    return f"{examples} · {'Evaluada' if evaluated else 'Sin evaluar'}"


def render_metrics(box: Any, turns: list[Turn]) -> None:
    """Fill the sidebar's metrics box with the latest estimation's figures."""
    with box:
        st.subheader("Última estimación")
        metrics, latest_failed = latest_metrics(turns)
        if metrics is None:
            st.info(NO_ESTIMATION_YET)
            return
        if latest_failed:
            st.caption(LATEST_FAILED)
        st.caption(f"{metrics['provider']} · `{metrics['model']}` · {_options_caption(metrics)}")
        total_input = (
            metrics["input_tokens"]
            + metrics["cache_read_input_tokens"]
            + metrics["cache_creation_input_tokens"]
        )
        left, right = st.columns(2)
        left.metric("Tokens de entrada", es_number(total_input))
        right.metric("Tokens de salida", es_number(metrics["output_tokens"]))
        duration = metrics["llm_duration_ms"]
        left.metric(
            "Tiempo de respuesta", f"{es_number(duration / 1000, 1)} s" if duration else "—"
        )
        cost = metrics["estimated_cost_usd"]
        right.metric("Coste", f"{es_number(cost, 4)} $" if cost is not None else "—")
        st.caption(
            f"Entrada: {es_number(metrics['input_tokens'])} sin caché · "
            f"{es_number(metrics['cache_read_input_tokens'])} de caché · "
            f"{es_number(metrics['cache_creation_input_tokens'])} escritos en caché"
        )
        if metrics["first_token_ms"] is not None:
            st.caption(f"Primer fragmento: {es_number(metrics['first_token_ms'] / 1000, 1)} s")
        if metrics.get("cache_status") == "hit":
            stored = cached_at_local(metrics)
            saved = metrics.get("saved_cost_usd")
            st.caption(
                "Desde caché: ahorrado "
                + (f"{es_number(saved, 4)} $" if saved is not None else "—")
                + (f" (guardada el {stored:%d/%m/%Y %H:%M})" if stored else "")
            )
        if metrics.get("cache_status"):
            st.caption(f"Caché de respuestas: {cache_label(metrics)}")
        note = fallback_note(metrics)
        if note:
            st.caption(f"{note}.")
        if metrics["score"] is not None:
            failed = metrics["failed_checks"]
            detail = f" (falla: {', '.join(failed)})" if failed else ""
            st.caption(f"Evaluación: {es_number(metrics['score'], 2)}{detail}")
        elif not metrics.get("evaluate", False):
            st.caption("Evaluación: sin evaluar")


def render_options() -> Options:
    """The "Opciones" sidebar section: provider, model, examples and evaluation for the next
    message.

    The widgets are keyed, so their values live in `st.session_state` across reruns. Changing
    one reruns the script, which (like a new message) interrupts an estimation in progress.
    """
    st.session_state.setdefault("opt_use_examples", True)
    st.session_state.setdefault("opt_evaluate", True)
    st.session_state.setdefault("opt_use_cache", True)
    provider = model = None
    cache_enabled = False
    with st.sidebar:
        st.subheader("Opciones")
        try:
            settings = _load_settings()
        except ValidationError as e:
            st.warning(f"Configuración no válida (revisa `.env`): {describe_config_error(e)}")
        else:
            providers = available_providers(settings)
            if st.session_state.get("opt_provider") not in providers:
                st.session_state.opt_provider = settings.llm_provider
            provider = st.selectbox(
                "Proveedor",
                providers,
                key="opt_provider",
                help="Proveedores con API key en `.env`; por defecto, `LLM_PROVIDER`.",
            )
            # Drawn after the provider: a model the selected provider does not offer (the
            # provider just changed) is reset to that provider's default model.
            choices = model_choices(settings, provider)
            if st.session_state.get("opt_model") not in choices:
                st.session_state.opt_model = choices[0]
            model = st.selectbox(
                "Modelo",
                choices,
                key="opt_model",
                help="Modelos del catálogo del proveedor elegido.",
            )
            st.caption(f"Configurado en `.env`: {settings.llm_provider} · `{settings.llm_model}`")
            cache_enabled = bool(settings.redis_url)
            order = fallback_order(settings, provider)
            if order:
                st.caption("Respaldo: " + " → ".join(f"{name} · {model}" for name, model in order))
            else:
                st.caption(
                    "Sin respaldo: define `LLM_PROVIDERS` en `.env` (por ejemplo "
                    "`anthropic,openai`) para probar otro proveedor si este falla."
                )
            missing = [name for name in PROVIDERS if name not in providers]
            if missing:
                st.caption(
                    "Sin API key: "
                    + ", ".join(
                        f"{name} (añade `{name.upper()}_API_KEY` en `.env`)" for name in missing
                    )
                )
        use_examples = st.toggle(
            "Usar los ejemplos (CAG)",
            key="opt_use_examples",
            help="Sin ellos, el system prompt solo lleva las instrucciones y el formato.",
        )
        evaluate = st.toggle(
            "Evaluar la estimación",
            key="opt_evaluate",
            help="Comprobaciones automáticas del texto (secciones, tabla, totales…); sin LLM.",
        )
        use_cache = st.toggle(
            "Usar caché",
            key="opt_use_cache",
            disabled=not cache_enabled,
            help=(
                "Reutiliza la estimación guardada para la misma transcripción y opciones. "
                "Desactívala para forzar una llamada nueva, que sustituye a la guardada."
            ),
        )
        if not cache_enabled:
            st.caption("Caché desactivada: define `REDIS_URL` en `.env` para activarla.")
        st.caption("Se aplican al siguiente mensaje. Cámbialas antes de enviar, no durante.")
    return {
        "provider": provider,
        "model": model,
        "use_examples": use_examples,
        "evaluate": evaluate,
        "use_cache": use_cache,
    }


def _example_title(summary: str, limit: int = 60) -> str:
    first = summary.split(". ")[0].strip()
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"


def render_context(use_examples: bool = True) -> None:
    """The static sidebar sections: the system prompt the next message will send (it follows
    the examples option) and the CAG examples."""
    with st.sidebar:
        prompt = build_system_prompt(use_examples)
        st.subheader("System prompt")
        variant = "con ejemplos" if use_examples else "sin ejemplos"
        with st.expander(f"Ver el prompt, {variant} ({es_number(len(prompt))} caracteres)"):
            st.code(prompt, language=None, wrap_lines=True, height=400)

        st.subheader(f"Contexto CAG ({len(ESTIMATION_EXAMPLES)} ejemplos)")
        if not use_examples:
            st.info(EXAMPLES_NOT_SENT)
        for index, example in enumerate(ESTIMATION_EXAMPLES, start=1):
            with st.expander(f"{index}. {_example_title(example['meeting_summary'])}"):
                st.caption(example["meeting_summary"])
                st.markdown(example["estimation"])


def _clear_history() -> None:
    """Callback of "Limpiar historial": runs before the next run, which draws the empty chat.
    The options (`opt_*` keys) are kept."""
    st.session_state.turns = []


def render_session(box: Any, turns: list[Turn]) -> None:
    """Fill the "Sesión" box: the comparison report of every estimation and the clear button."""
    with box:
        st.subheader("Sesión")
        entries, skipped = report_entries(turns)
        generated_at = datetime.now()
        st.download_button(
            "Descargar comparativa",
            data=comparison_report(entries, skipped=skipped, generated_at=generated_at)
            if entries
            else "",
            file_name=comparison_filename(len(entries), generated_at),
            mime="text/html",
            key="comparison-report",
            on_click="ignore",
            disabled=not entries,
            icon=":material/download:",
        )
        count = len(entries)
        st.caption(
            f"{count} {'estimación' if count == 1 else 'estimaciones'} en la sesión. "
            "Los informes se descargan en el navegador: no se guarda nada en el servidor."
        )
        st.button(
            "Limpiar historial",
            key="clear-history",
            on_click=_clear_history,
            disabled=not turns,
            icon=":material/delete:",
        )


def _chat(options: Options | None = None) -> None:
    """The conversation: redraw the turns, then answer a new transcription if there is one."""
    if "turns" not in st.session_state:
        st.session_state.turns = []
    for index, turn in enumerate(st.session_state.turns):
        _render_turn(turn, index)

    text = st.chat_input(INPUT_PLACEHOLDER)
    if not text:
        return

    created_at = datetime.now().astimezone()
    turn: Turn = {"transcription": text, "reply": None}
    index = len(st.session_state.turns)
    st.session_state.turns.append(turn)
    with st.chat_message("user"):
        st.markdown(text)

    problem = validate_transcription(text)
    if problem is not None:
        turn["reply"] = _assistant("invalid", problem)
        _render_reply(turn["reply"])
        return

    reply = None
    try:
        with st.chat_message("assistant"):
            reply = stream_reply(text, options, created_at)
            _reply_footer(text, reply, index)
    finally:
        # Interrupted (Streamlit raises inside st.write_stream): record the note on this turn.
        turn["reply"] = reply or _assistant("invalid", INTERRUPTED)


def main() -> None:
    st.set_page_config(page_title=TITLE, page_icon="🧮")
    st.title(TITLE)
    st.caption(DESCRIPTION)

    # The metrics and session boxes come early in the sidebar but are filled last, after the
    # stream, so they include the estimation just made. When Streamlit stops this run (a new
    # message or a widget change), the exception skips the fill: the new run redraws everything.
    metrics_box = st.sidebar.container()
    options = render_options()
    session_box = st.sidebar.container()
    render_context(options["use_examples"])
    _chat(options)
    render_metrics(metrics_box, st.session_state.turns)
    render_session(session_box, st.session_state.turns)


main()
