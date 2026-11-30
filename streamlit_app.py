"""Streamlit chat for the CAG estimator: paste a meeting transcription, get an estimation.

Run from the repository root with `uv run streamlit run streamlit_app.py`.

Each message is one transcription and gets one independent estimation, streamed in process
by `app.services.llm_service.stream_estimation()`, with the same system prompt (role +
`ESTIMATION_EXAMPLES`) and request as `POST /api/v1/estimate`. Earlier turns are never sent to
the LLM: `st.session_state` only keeps the conversation on screen. Keys come from `.env`
through `app.config.get_settings()`, as for the API.

The sidebar shows the metrics of the latest estimation (stored with each reply as
`reply["metrics"]`), the configured model, the system prompt and the CAG examples.
"""

from collections.abc import Iterator
from typing import Any

import streamlit as st
from pydantic import ValidationError

from app.config import Settings, describe_config_error, get_settings
from app.context.examples import ESTIMATION_EXAMPLES
from app.logging_config import configure_logging, get_logger
from app.schemas.estimation import (
    MAX_TRANSCRIPTION_CHARS,
    MIN_TRANSCRIPTION_CHARS,
    EstimationRequest,
)
from app.services.llm_service import (
    EstimationResult,
    EstimationStream,
    IncompleteEstimationError,
    LLMServiceError,
    LLMUpstreamError,
    UnsupportedModelError,
    UnsupportedProviderError,
    build_system_prompt,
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

# An assistant reply: {"role": "assistant", "kind": ..., "content": str}, plus "metrics"
# (see `estimation_metrics`) on estimations; kind: "estimation", "invalid" (warning), "error".
Message = dict[str, Any]
# A conversation turn: {"transcription": str, "reply": Message | None}. `reply` stays None
# while the turn is being answered, and is set by the run that answers it, whenever it ends.
Turn = dict[str, Any]


# --------------------------------------------------------------------------- logic


def _es_number(value: float, decimals: int = 0) -> str:
    """Spanish number format: 6847 -> '6.847', 0.012906 (4) -> '0,0129', 8776.5/1000 (1) -> '8,8'."""
    text = f"{value:,.{decimals}f}"
    return text.replace(",", "\0").replace(".", ",").replace("\0", ".")


def estimation_metrics(result: EstimationResult) -> dict[str, Any]:
    """The summary of a call stored with its reply: what the sidebar shows and the reports
    reuse. Plain values only (JSON-serialisable); no transcription, estimation text or key."""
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
        "score": evaluation.score if evaluation else None,
        "failed_checks": list(evaluation.failed) if evaluation else None,
    }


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
                f"{_es_number(MAX_TRANSCRIPTION_CHARS)} caracteres y tiene "
                f"{_es_number(len(text))}."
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
    elif isinstance(error, (UnsupportedProviderError, UnsupportedModelError)):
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


def stream_reply(text: str) -> Message:
    """Stream the estimation of one transcription into the current assistant message.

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

    stream: EstimationStream | None = None
    try:
        stream = stream_estimation(text, settings)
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
    return {**_assistant("estimation", result.estimation), "metrics": estimation_metrics(result)}


def _assistant(kind: str, content: str) -> Message:
    return {"role": "assistant", "kind": kind, "content": content}


# --------------------------------------------------------------------------- page


def _render_reply(message: Message) -> None:
    with st.chat_message("assistant"):
        if message["kind"] == "error":
            st.error(message["content"])
        elif message["kind"] == "invalid":
            st.warning(message["content"])
        else:
            st.markdown(message["content"])


def _render_turn(turn: Turn) -> None:
    """Redraw a past turn. A turn with no reply was interrupted: with Streamlit's fast reruns,
    a new message stops the old run, which only stops at its next Streamlit call, in its own
    thread, while this new run is already drawing the history. So the note is shown here
    rather than left to the old run (which still records a reply when it stops)."""
    with st.chat_message("user"):
        st.markdown(turn["transcription"])
    _render_reply(turn["reply"] or _assistant("invalid", INTERRUPTED))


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
        st.caption(f"{metrics['provider']} · `{metrics['model']}`")
        total_input = (
            metrics["input_tokens"]
            + metrics["cache_read_input_tokens"]
            + metrics["cache_creation_input_tokens"]
        )
        left, right = st.columns(2)
        left.metric("Tokens de entrada", _es_number(total_input))
        right.metric("Tokens de salida", _es_number(metrics["output_tokens"]))
        duration = metrics["llm_duration_ms"]
        left.metric(
            "Tiempo de respuesta", f"{_es_number(duration / 1000, 1)} s" if duration else "—"
        )
        cost = metrics["estimated_cost_usd"]
        right.metric("Coste", f"{_es_number(cost, 4)} $" if cost is not None else "—")
        st.caption(
            f"Entrada: {_es_number(metrics['input_tokens'])} sin caché · "
            f"{_es_number(metrics['cache_read_input_tokens'])} de caché · "
            f"{_es_number(metrics['cache_creation_input_tokens'])} escritos en caché"
        )
        if metrics["first_token_ms"] is not None:
            st.caption(f"Primer fragmento: {_es_number(metrics['first_token_ms'] / 1000, 1)} s")
        if metrics["score"] is not None:
            failed = metrics["failed_checks"]
            detail = f" (falla: {', '.join(failed)})" if failed else ""
            st.caption(f"Evaluación: {_es_number(metrics['score'], 2)}{detail}")


def _example_title(summary: str, limit: int = 60) -> str:
    first = summary.split(". ")[0].strip()
    return first if len(first) <= limit else first[: limit - 1].rstrip() + "…"


def render_context() -> None:
    """The static sidebar sections: configured model, system prompt and CAG examples."""
    with st.sidebar:
        st.subheader("Modelo configurado")
        try:
            settings = _load_settings()
        except ValidationError as e:
            st.warning(f"Configuración no válida (revisa `.env`): {describe_config_error(e)}")
        else:
            st.caption(f"{settings.llm_provider} · `{settings.llm_model}`")

        prompt = build_system_prompt()
        st.subheader("System prompt")
        with st.expander(f"Ver el prompt ({_es_number(len(prompt))} caracteres)"):
            st.code(prompt, language=None, wrap_lines=True, height=400)

        st.subheader(f"Contexto CAG ({len(ESTIMATION_EXAMPLES)} ejemplos)")
        for index, example in enumerate(ESTIMATION_EXAMPLES, start=1):
            with st.expander(f"{index}. {_example_title(example['meeting_summary'])}"):
                st.caption(example["meeting_summary"])
                st.markdown(example["estimation"])


def _chat() -> None:
    """The conversation: redraw the turns, then answer a new transcription if there is one."""
    if "turns" not in st.session_state:
        st.session_state.turns = []
    for turn in st.session_state.turns:
        _render_turn(turn)

    text = st.chat_input(INPUT_PLACEHOLDER)
    if not text:
        return

    turn: Turn = {"transcription": text, "reply": None}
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
            reply = stream_reply(text)
    finally:
        # Interrupted (Streamlit raises inside st.write_stream): record the note on this turn.
        turn["reply"] = reply or _assistant("invalid", INTERRUPTED)


def main() -> None:
    st.set_page_config(page_title=TITLE, page_icon="🧮")
    st.title(TITLE)
    st.caption(DESCRIPTION)

    # The metrics box comes first in the sidebar but is filled last, after the stream, so it
    # shows the estimation just made. When Streamlit stops this run (a new message), the
    # exception skips the fill: the new run redraws everything.
    metrics_box = st.sidebar.container()
    render_context()
    _chat()
    render_metrics(metrics_box, st.session_state.turns)


main()
