"""Streamlit chat for the CAG estimator: paste a meeting transcription, get an estimation.

Run from the repository root with `uv run streamlit run streamlit_app.py`.

Each message is one transcription and gets one independent estimation, made in process by
`app.services.llm_service.generate_estimation()`, with the same system prompt (role +
`ESTIMATION_EXAMPLES`) as `POST /api/v1/estimate`. Earlier turns are never sent to the LLM:
`st.session_state` only keeps the conversation on screen. Keys come from `.env` through
`app.config.get_settings()`, as for the API.
"""

from typing import Any

import streamlit as st
from pydantic import ValidationError

from app.config import Settings, describe_config_error, get_settings
from app.logging_config import configure_logging, get_logger
from app.schemas.estimation import (
    MAX_TRANSCRIPTION_CHARS,
    MIN_TRANSCRIPTION_CHARS,
    EstimationRequest,
)
from app.services.llm_service import (
    IncompleteEstimationError,
    LLMServiceError,
    LLMUpstreamError,
    UnsupportedModelError,
    UnsupportedProviderError,
    generate_estimation,
)

log = get_logger("app.streamlit_app")

TITLE = "Estimador de software (CAG)"
DESCRIPTION = (
    "Pega la transcripción (o el resumen) de una reunión con el cliente y recibirás una "
    "estimación de software: desglose de tareas con horas y costes, total, equipo y duración. "
    "Cada mensaje es una estimación independiente: el modelo no ve los mensajes anteriores."
)
INPUT_PLACEHOLDER = "Pega aquí la transcripción de la reunión…"
SPINNER_TEXT = "Generando la estimación…"

# A conversation message: {"role": "user" | "assistant", "kind": ..., "content": str}.
# kind: "transcription" (user), "estimation", "invalid" or "error" (assistant).
Message = dict[str, Any]


# --------------------------------------------------------------------------- logic


def _format_chars(n: int) -> str:
    """Spanish thousands separator: 50000 -> '50.000'."""
    return f"{n:,}".replace(",", ".")


def validate_transcription(text: str) -> str | None:
    """Check the text with the endpoint's request schema; return an error message or None."""
    try:
        EstimationRequest(transcription=text)
    except ValidationError:
        if len(text) > MAX_TRANSCRIPTION_CHARS:
            return (
                f"La transcripción es demasiado larga: el máximo son "
                f"{_format_chars(MAX_TRANSCRIPTION_CHARS)} caracteres y tiene "
                f"{_format_chars(len(text))}."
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


def estimate(text: str) -> Message:
    """Estimate one transcription; return the assistant message (estimation or error)."""
    try:
        settings = _load_settings()
    except ValidationError as e:
        log.warning("ui_estimation_failed", error_type="InvalidConfiguration")
        return _assistant(
            "error", f"Configuración no válida (revisa `.env`): {describe_config_error(e)}"
        )
    try:
        result = generate_estimation(text, settings)
    except LLMServiceError as e:
        # The service has already logged the details of the call.
        log.warning("ui_estimation_failed", error_type=type(e).__name__)
        return _assistant("error", _error_message(e))
    return _assistant("estimation", result.estimation)


def _assistant(kind: str, content: str) -> Message:
    return {"role": "assistant", "kind": kind, "content": content}


# --------------------------------------------------------------------------- page


def _render(message: Message) -> None:
    with st.chat_message(message["role"]):
        if message["kind"] == "error":
            st.error(message["content"])
        elif message["kind"] == "invalid":
            st.warning(message["content"])
        else:
            st.markdown(message["content"])


def main() -> None:
    st.set_page_config(page_title=TITLE, page_icon="🧮")
    st.title(TITLE)
    st.caption(DESCRIPTION)

    if "messages" not in st.session_state:
        st.session_state.messages = []
    for message in st.session_state.messages:
        _render(message)

    text = st.chat_input(INPUT_PLACEHOLDER)
    if not text:
        return

    user_message: Message = {"role": "user", "kind": "transcription", "content": text}
    st.session_state.messages.append(user_message)
    _render(user_message)

    problem = validate_transcription(text)
    if problem is not None:
        reply = _assistant("invalid", problem)
    else:
        with st.spinner(SPINNER_TEXT):
            reply = estimate(text)
    st.session_state.messages.append(reply)
    _render(reply)


main()
