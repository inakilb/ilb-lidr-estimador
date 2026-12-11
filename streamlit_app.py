"""Streamlit chat for the CAG estimator: paste a meeting transcription, get an estimation.

Run from the repository root, with the API running:

    uv run uvicorn app.main:app            # the API, http://localhost:8000
    uv run streamlit run streamlit_app.py  # this chat, http://localhost:8501

The chat is a client of the API, like any other frontend (`api_client`): each message is one
transcription, sent to `POST /api/v1/estimate/stream` with the sidebar options, and its
estimation is streamed from the `token` events; the `done` event's `EstimationResponse` gives
the metrics. Earlier turns are never sent: `st.session_state` only keeps the conversation on
screen. The API validates the text (its 422 becomes a warning) and holds the API keys; the chat
reads only `ESTIMATOR_API_BASE_URL`, `APP_ENV` and `LOG_LEVEL`.

The sidebar shows the metrics of the latest estimation (stored with each reply as
`reply["metrics"]`), the request options from `GET /api/v1/config` (provider, model, examples,
evaluation, cache) used for the next message, the session section (comparison report, clear
history), and the system prompt and CAG examples from `GET /api/v1/context`. Each estimation
can be downloaded as an HTML report (`app.report`), built in memory: nothing is stored on the
server.
"""

from collections.abc import Iterator
from datetime import datetime
from typing import Any

import streamlit as st
from pydantic import ValidationError

import api_client
from api_client import ApiError, ApiUnavailable, ChatSettings, EstimatorClient
from app.logging_config import configure_logging, get_logger
from app.report import (
    PARAMETER_LABELS,
    ReportEntry,
    cache_label,
    cached_at_local,
    comparison_filename,
    comparison_report,
    es_number,
    estimation_filename,
    estimation_report,
    fallback_note,
    parameter_label,
)
from app.schemas.limits import MAX_DESCRIPTION_CHARS, MIN_DESCRIPTION_CHARS

log = get_logger("app.streamlit_app")

TITLE = "Estimador de software (CAG)"
DESCRIPTION = (
    "Pega la transcripción (o el resumen) de una reunión con el cliente, elige el tipo de "
    "proyecto, el nivel de detalle y el formato, y pulsa «Estimar»: recibirás una estimación "
    "de software con el desglose de tareas, horas, costes, equipo y duración. Cada estimación "
    "es independiente: el modelo no ve las anteriores."
)
INPUT_PLACEHOLDER = "Pega aquí la transcripción de la reunión o la descripción del proyecto…"
ESTIMATE_LABEL = "Estimar"
PREVIEW_LABEL = "Ver prompt"
PARTIAL_DISCARDED = "Se ha descartado la estimación parcial."
NO_ESTIMATION_YET = "Todavía no hay ninguna estimación."
LATEST_FAILED = (
    "La última llamada no produjo una estimación; se muestran las métricas de la anterior."
)
INTERRUPTED = (
    "Estimación interrumpida: se envió otra estimación (o se recargó la página) antes de que "
    "terminara. Vuelve a pulsar «Estimar» si la necesitas."
)
EXAMPLES_NOT_SENT = "Con las opciones actuales, los ejemplos no se envían al modelo."
NO_PROVIDERS = "La API no tiene ningún proveedor disponible (ninguno con API key)."
NO_KEY_HINT = "Solo aparecen los proveedores con API key configurada en la API."
CONTEXT_UNAVAILABLE = "No se ha podido cargar desde la API."
START_API = "Arráncala con `uv run uvicorn app.main:app`"
INVALID_BASE_URL = (
    "`ESTIMATOR_API_BASE_URL` no es válida: debe ser una URL `http(s)://host[:puerto]`, sin ruta."
)

# An assistant reply: {"role": "assistant", "kind": ..., "content": str}, plus "metrics"
# (see `metrics_from_response`) on estimations; kind: "estimation", "invalid" (warning), "error".
Message = dict[str, Any]
# A conversation turn: {"transcription": str, "reply": Message | None}. `reply` stays None
# while the turn is being answered, and is set by the run that answers it, whenever it ends.
Turn = dict[str, Any]
# The request options chosen in the sidebar: the prompt parameters {"project_type": str,
# "detail_level": str, "output_format": str} and {"provider": str | None, "model": str | None,
# "use_examples": bool, "evaluate": bool, "use_cache": bool}. Provider, model and the parameters
# are None when the API's configuration could not be loaded: the API then uses its defaults for
# provider and model, and the parameters fall back to DEFAULT_OPTIONS (the defaults /config
# suggests), since the API requires them.
Options = dict[str, Any]
PARAMETER_NAMES = ("project_type", "detail_level", "output_format")
DEFAULT_OPTIONS: Options = {
    "project_type": "web_saas",
    "detail_level": "detailed",
    "output_format": "phases_table",
    "provider": None,
    "model": None,
    "use_examples": True,
    "evaluate": True,
    "use_cache": True,
}


# --------------------------------------------------------------------------- logic


def metrics_from_response(done: dict[str, Any], created_at: datetime) -> dict[str, Any]:
    """The summary of a call stored with its reply, from the `done` event's
    `EstimationResponse`: what the sidebar shows and the reports reuse. Plain values only; no
    transcription, estimation text or key. `created_at` is when the message was sent (local
    time, with offset)."""
    usage = done["usage"]
    validation = done.get("validation")
    cache = done.get("cache") or {}
    fallback = done.get("fallback")
    return {
        "provider": done["provider"],
        "model": done["model"],
        "input_tokens": usage["input_tokens"],
        "cache_read_input_tokens": usage["cache_read_input_tokens"],
        "cache_creation_input_tokens": usage["cache_creation_input_tokens"],
        "output_tokens": usage["output_tokens"],
        "estimated_cost_usd": done.get("estimated_cost_usd"),
        "llm_duration_ms": done.get("llm_duration_ms"),
        "first_token_ms": done.get("first_token_ms"),
        "use_examples": done.get("use_examples", True),
        "prompt_version": done.get("prompt_version"),
        "project_type": done.get("project_type"),
        "detail_level": done.get("detail_level"),
        "output_format": done.get("output_format"),
        # Whether the estimation was evaluated: the API returns a validation when the request
        # asked for one and the format is the one the evaluation checks.
        "evaluate": validation is not None,
        "created_at": created_at.isoformat(timespec="seconds"),
        "score": validation["score"] if validation else None,
        "failed_checks": (
            [name for name, ok in validation["checks"].items() if ok is False]
            if validation
            else None
        ),
        # Response cache: on a hit this request cost nothing; the saved call is recorded.
        "cache_status": cache.get("status"),
        "cached_at": cache.get("cached_at"),
        "saved_cost_usd": cache.get("saved_cost_usd"),
        # Fallback (LLM_PROVIDERS): what was requested and what failed; provider and model above
        # are the ones that answered.
        "fallback_from_provider": fallback["requested_provider"] if fallback else None,
        "fallback_from_model": fallback["requested_model"] if fallback else None,
        "fallback_reason": fallback["reason"] if fallback else None,
        "fallback_attempts": (
            [
                {"provider": a["provider"], "model": a["model"], "reason": a["reason"]}
                for a in fallback["attempts"]
            ]
            if fallback
            else None
        ),
    }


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


def transcription_problem(error: ApiError, text: str) -> str | None:
    """The Spanish warning for the API's 422 on the length of the text (sent as `description`),
    or None when the error is about something else. The API validates; the lengths only word
    the message."""
    if error.status_code != 422 or not isinstance(error.detail, list):
        return None
    for item in error.detail:
        if list(item.get("loc", []))[-1:] != ["description"]:
            continue
        if item.get("type") == "string_too_long":
            return (
                f"La transcripción es demasiado larga: el máximo son "
                f"{es_number(MAX_DESCRIPTION_CHARS)} caracteres y tiene "
                f"{es_number(len(text))}."
            )
        return (
            f"La transcripción debe tener al menos {MIN_DESCRIPTION_CHARS} caracteres "
            f"(sin contar los espacios del principio y del final); tiene {len(text.strip())}. "
            "Pega la transcripción completa de la reunión."
        )
    return None


def api_problem(error: Exception) -> str:
    """Why the API could not be used, in Spanish (no key, no transcription)."""
    if isinstance(error, ApiUnavailable):
        return (
            f"La API no está disponible en `{error.base_url}`. {START_API} o revisa "
            "`ESTIMATOR_API_BASE_URL`."
        )
    if isinstance(error, ApiError) and error.status_code == 500:
        return f"La API no está bien configurada (revisa su `.env`): {error.detail}"
    if isinstance(error, ApiError):
        return f"La API respondió con un error ({error.status_code}): {error.detail}"
    return INVALID_BASE_URL


def error_message(error: ApiError | ApiUnavailable) -> str:
    """A short Spanish explanation plus the API's message (safe: no key, no text)."""
    if isinstance(error, ApiUnavailable) or (error.status_code == 500 and error.reason is None):
        return api_problem(error)  # unreachable, or the API's own configuration is invalid
    if error.retryable:
        intro = "El proveedor del LLM no está disponible ahora mismo. Vuelve a intentarlo."
    elif error.reason == "incomplete":
        intro = "El modelo no devolvió una estimación completa."
    elif error.status_code in (422, 501):
        intro = "Configuración no soportada."
    elif error.status_code == 502:
        intro = "Error del proveedor del LLM."
    else:  # 500, an internal error event, or anything unexpected
        intro = "No se pudo generar la estimación."
    return f"{intro}\n\nDetalle: {error}"


@st.cache_resource
def _configure_logging_once(app_env: str, log_level: str) -> bool:
    """Streamlit reruns the script on every interaction: configure logging once per process."""
    configure_logging(app_env, log_level)
    return True


def _load_settings() -> ChatSettings | None:
    """Read the chat's settings (from `.env` / environment) and set up logging; None when
    `ESTIMATOR_API_BASE_URL` is invalid (the page shows why)."""
    try:
        settings = ChatSettings()
    except ValidationError:
        _configure_logging_once("development", "INFO")
        return None
    _configure_logging_once(settings.app_env, settings.log_level)
    return settings


def _fetch(
    client: EstimatorClient | None, what: str, **kwargs: Any
) -> tuple[dict[str, Any] | None, str | None]:
    """`client.config()` or `client.context(...)`, and the problem to show when it fails."""
    if client is None:
        return None, INVALID_BASE_URL
    try:
        return getattr(client, what)(**kwargs), None
    except (ApiError, ApiUnavailable) as e:
        return None, api_problem(e)


def stream_reply(
    client: EstimatorClient | None,
    text: str,
    options: Options | None = None,
    created_at: datetime | None = None,
) -> Message:
    """Stream the estimation of one transcription, with the sidebar options, into the current
    assistant message.

    Returns the message to store: the final estimation, the validation warning, or the error
    (partial text, if any, is discarded). The stream is always closed when this returns or is
    interrupted (a new message makes Streamlit stop the run), which closes the HTTP response:
    the API then stops the estimation and logs it as cancelled.
    """
    if client is None:
        log.warning("ui_estimation_failed", status_code=None, reason="invalid_base_url")
        st.error(INVALID_BASE_URL)
        return _assistant("error", INVALID_BASE_URL)

    options = {**DEFAULT_OPTIONS, **(options or {})}
    for name in PARAMETER_NAMES:  # unknown when /config failed: the suggested defaults
        options[name] = options[name] or DEFAULT_OPTIONS[name]
    created_at = created_at or datetime.now().astimezone()
    stream = client.stream_estimation(text, options)
    shown: list[str] = []

    def deltas() -> Iterator[str]:
        for delta in stream:
            shown.append(delta)
            yield delta

    try:
        st.write_stream(deltas())
    except (ApiError, ApiUnavailable) as e:
        problem = transcription_problem(e, text) if isinstance(e, ApiError) else None
        if problem is not None:  # the API rejected the text before any LLM call
            st.warning(problem)
            return _assistant("invalid", problem)
        log.warning(
            "ui_estimation_failed",
            status_code=getattr(e, "status_code", None),
            reason="unavailable" if isinstance(e, ApiUnavailable) else e.reason,
            partial=bool(shown),
            request_id=stream.request_id,
        )
        message = error_message(e)
        if shown:
            message = f"{message}\n\n{PARTIAL_DISCARDED}"
        st.error(message)
        return _assistant("error", message)
    finally:
        stream.close()
    done = stream.result
    assert done is not None  # the iteration ended normally
    return {
        **_assistant("estimation", done["estimation"]),
        "metrics": metrics_from_response(done, created_at),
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
    _render_user(turn)
    _render_reply(turn["reply"] or _assistant("invalid", INTERRUPTED), turn["transcription"], index)


def _render_user(turn: Turn) -> None:
    """The submitted text, with the prompt parameters it was sent with."""
    with st.chat_message("user"):
        st.markdown(turn["transcription"])
        if turn.get("parameters"):
            st.caption(parameters_caption(turn["parameters"]))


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


def _form_key(name: str) -> str:
    return f"form_{name}"


def form_parameters(config: dict[str, Any] | None) -> dict[str, str | None]:
    """The prompt parameters and prompt version of the form's last submission (Streamlit commits
    a form's values to `st.session_state` when it is submitted, before the run starts), or the
    defaults /config suggests before any submission. A value the API no longer offers falls back
    to its default; without /config, the suggested defaults of DEFAULT_OPTIONS and no version
    (the API's default)."""
    parameters: dict[str, str | None] = {}
    for name in PARAMETER_NAMES:
        options = config["parameters"][name] if config is not None else None
        default = options["default"] if options else DEFAULT_OPTIONS[name]
        value = st.session_state.get(_form_key(name))
        allowed = options["values"] if options else [default]
        parameters[name] = value if value in allowed else default
    version = st.session_state.get(_form_key("prompt_version"))
    if config is None:
        parameters["prompt_version"] = None
    else:
        known = config["prompt_versions"]
        parameters["prompt_version"] = version if version in known else config["prompt_version"]
    return parameters


def parameters_caption(parameters: dict[str, str | None]) -> str:
    """Project type · detail level · output format, with their Spanish names, and the prompt
    version when known."""
    caption = " · ".join(parameter_label(name, parameters.get(name)) for name in PARAMETER_NAMES)
    version = parameters.get("prompt_version")
    return f"{caption} · prompt {version}" if version else caption


def render_form(config: dict[str, Any] | None) -> tuple[str | None, str]:
    """The estimation form (session 4): the description, the three prompt parameters, the prompt
    version and the "Estimar" and "Ver prompt" buttons. Returns the pressed button ("estimate", "preview" or
    None) and the description. The fields are kept after submitting (re-estimate the same text
    with other parameters). Without /config, the selectors are left out (the defaults are sent).
    """
    with st.form("estimation_form", clear_on_submit=False):
        description = st.text_area(
            "Descripción del proyecto",
            key="form_description",
            height=200,
            placeholder=INPUT_PLACEHOLDER,
        )
        if config is not None:
            current = form_parameters(config)
            columns = st.columns(len(PARAMETER_NAMES))
            for column, name in zip(columns, PARAMETER_NAMES, strict=True):
                values = config["parameters"][name]["values"]
                key = _form_key(name)
                if st.session_state.get(key) not in values:
                    st.session_state[key] = current[name]
                with column:
                    st.selectbox(
                        PARAMETER_LABELS[name][0],
                        values,
                        key=key,
                        format_func=lambda v, name=name: parameter_label(name, v),
                    )
            key = _form_key("prompt_version")
            if st.session_state.get(key) not in config["prompt_versions"]:
                st.session_state[key] = current["prompt_version"]
            st.selectbox(
                "Versión del prompt",
                config["prompt_versions"],
                key=key,
                help=(
                    "v3 (por defecto) envía solo los ejemplos del tipo de proyecto; v2, todos; "
                    "v1 es el prompt anterior a los parámetros."
                ),
            )
            st.caption(
                "El prompt se construye con estos parámetros. «Ver prompt» lo muestra en el "
                "panel lateral sin estimar."
            )
        buttons = st.columns(2)
        with buttons[0]:
            estimate = st.form_submit_button(
                ESTIMATE_LABEL, type="primary", key="form_estimate", width="stretch"
            )
        with buttons[1]:
            preview = st.form_submit_button(PREVIEW_LABEL, key="form_preview", width="stretch")
    action = "estimate" if estimate else "preview" if preview else None
    return action, description or ""


def render_options(config: dict[str, Any] | None, problem: str | None) -> Options:
    """The "Opciones" sidebar section: provider, model, examples, evaluation and cache for the
    next estimation, from the API's `GET /api/v1/config`. The prompt parameters are in the form.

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
        if config is not None and not config["providers"]:
            st.warning(NO_PROVIDERS)
        elif config is None:
            st.warning(problem)
        else:
            providers = {entry["name"]: entry for entry in config["providers"]}
            names = list(providers)
            if st.session_state.get("opt_provider") not in names:
                st.session_state.opt_provider = names[0]  # the configured provider comes first
            provider = st.selectbox(
                "Proveedor",
                names,
                key="opt_provider",
                help="Proveedores con API key en la API; por defecto, su `LLM_PROVIDER`.",
            )
            # Drawn after the provider: a model the selected provider does not offer (the
            # provider just changed) is reset to that provider's default model.
            choices = providers[provider]["models"]
            if st.session_state.get("opt_model") not in choices:
                st.session_state.opt_model = choices[0]
            model = st.selectbox(
                "Modelo",
                choices,
                key="opt_model",
                help="Modelos del catálogo del proveedor elegido.",
            )
            st.caption(f"Configurado en la API: {config['provider']} · `{config['model']}`")
            cache_enabled = config["cache_enabled"]
            order = providers[provider]["fallbacks"]
            if order:
                st.caption(
                    "Respaldo: " + " → ".join(f"{f['provider']} · {f['model']}" for f in order)
                )
            else:
                st.caption(
                    "Sin respaldo: define `LLM_PROVIDERS` en el `.env` de la API (por ejemplo "
                    "`anthropic,openai,gemini`) para probar otro proveedor si este falla."
                )
            st.caption(NO_KEY_HINT)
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
        if config is not None and config["providers"] and not cache_enabled:
            st.caption("Caché desactivada: define `REDIS_URL` en el `.env` de la API.")
        st.caption("Se aplican a la siguiente estimación. Cámbialas antes de estimar, no durante.")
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


def render_context(
    context: dict[str, Any] | None,
    use_examples: bool = True,
    parameters: dict[str, str] | None = None,
) -> None:
    """The static sidebar sections, from the API's `GET /api/v1/context` (asked for the prompt
    parameters of the form's last submission): the system prompt for them (it also follows the
    examples option) and the CAG examples. A form does not rerun the app until it is
    submitted, so a caption names the parameters the prompt was built for."""
    with st.sidebar:
        st.subheader("System prompt")
        if context is None:
            st.info(CONTEXT_UNAVAILABLE)
            st.subheader("Contexto CAG")
            st.info(CONTEXT_UNAVAILABLE)
            return
        prompts = context["system_prompts"]
        prompt = prompts["with_examples"] if use_examples else prompts["without_examples"]
        variant = "con ejemplos" if use_examples else "sin ejemplos"
        with st.expander(f"Ver el prompt, {variant} ({es_number(len(prompt))} caracteres)"):
            st.code(prompt, language=None, wrap_lines=True, height=400)
        if parameters:
            st.caption(
                f"Para: {parameters_caption(parameters)}. Cambia los parámetros en el formulario "
                "y pulsa «Ver prompt» o «Estimar» para actualizarlo."
            )

        examples = context["examples"]
        st.subheader(f"Contexto CAG ({len(examples)} ejemplos)")
        if not use_examples:
            st.info(EXAMPLES_NOT_SENT)
        for index, example in enumerate(examples, start=1):
            kind = example.get("project_type")
            label = f" · {parameter_label('project_type', kind)}" if kind else ""
            with st.expander(f"{index}. {_example_title(example['meeting_summary'])}{label}"):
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


def _chat(
    client: EstimatorClient | None,
    options: Options | None = None,
    config: dict[str, Any] | None = None,
) -> None:
    """The page body: the form, then the results, newest first. A new estimation is streamed
    into a container right below the form, filled after the earlier results are drawn, so they
    stay visible while it streams."""
    if "turns" not in st.session_state:
        st.session_state.turns = []
    action, text = render_form(config)
    new_box = st.container()
    for index in reversed(range(len(st.session_state.turns))):
        _render_turn(st.session_state.turns[index], index)

    if action != "estimate":  # "Ver prompt" only refreshes the sidebar (already done)
        return

    created_at = datetime.now().astimezone()
    parameters = form_parameters(config)
    turn: Turn = {"transcription": text, "parameters": parameters, "reply": None}
    index = len(st.session_state.turns)
    st.session_state.turns.append(turn)
    reply = None
    try:
        with new_box:
            _render_user(turn)
            with st.chat_message("assistant"):
                reply = stream_reply(client, text, {**(options or {}), **parameters}, created_at)
                _reply_footer(text, reply, index)
    finally:
        # Interrupted (Streamlit raises inside st.write_stream): record the note on this turn.
        turn["reply"] = reply or _assistant("invalid", INTERRUPTED)


def main() -> None:
    st.set_page_config(page_title=TITLE, page_icon="🧮")
    st.title(TITLE)
    st.caption(DESCRIPTION)

    settings = _load_settings()
    client = EstimatorClient(api_client.make_http_client(settings)) if settings else None
    try:
        # The metrics and session boxes come early in the sidebar but are filled last, after the
        # stream, so they include the estimation just made. When Streamlit stops this run (a
        # new message or a widget change), the exception skips the fill: the new run redraws
        # everything.
        metrics_box = st.sidebar.container()
        config, problem = _fetch(client, "config")
        options = render_options(config, problem)
        session_box = st.sidebar.container()
        # The form is drawn later, in the page body, but its submitted values are already in
        # st.session_state: the sidebar prompt follows the last submission.
        parameters = form_parameters(config)
        context, _ = _fetch(client, "context", parameters=parameters)
        render_context(context, options["use_examples"], parameters)
        _chat(client, options, config)
        render_metrics(metrics_box, st.session_state.turns)
        render_session(session_box, st.session_state.turns)
    finally:
        if client is not None:
            client.http.close()


main()
