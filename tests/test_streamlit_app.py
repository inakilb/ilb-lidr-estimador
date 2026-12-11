"""Streamlit chat UI (spec: streamlit-chat), run offline with AppTest: the chat talks to the real
API app through Starlette's TestClient (`api_client.make_http_client` patched), and the API's
LLM calls are faked (`_completion`), so every test runs end to end without a server or a key."""

import ast
import json
import logging
import re
import subprocess
import sys
from datetime import datetime

import httpx
import litellm
import pytest
import streamlit
from fastapi.testclient import TestClient
from streamlit.runtime.scriptrunner_utils.exceptions import StopException
from streamlit.testing.v1 import AppTest

import api_client
from app.main import app as api_app
from app.prompts.loader import select_examples
from app.schemas.limits import MAX_DESCRIPTION_CHARS
from app.schemas.parameters import (
    DEFAULT_PROMPT_PARAMETERS,
    DetailLevel,
    OutputFormat,
    ProjectType,
    PromptParameters,
)
from app.services import llm_service
from helpers import (
    FAKE_ANTHROPIC_KEY,
    FAKE_OPENAI_KEY,
    REPO_ROOT,
    FakeAnthropicStream,
    FakeGeminiStream,
    FakeOpenAIStream,
    anthropic_response,
    events,
    gemini_chunks,
    openai_chunks,
    status_error,
)

APP_FILE = REPO_ROOT / "streamlit_app.py"

TRANSCRIPTION_1 = (
    "Reunión con la clínica dental: quieren una web con reserva de citas online, "
    "recordatorios por SMS y un panel para que la recepcionista gestione la agenda."
)
TRANSCRIPTION_2 = (
    "Reunión con la academia de idiomas: necesitan una app móvil para que los alumnos "
    "vean sus horarios, descarguen material y paguen las mensualidades con tarjeta."
)
ESTIMATION_1 = "## Estimación: Web de citas\n\n### Desglose de tareas\n\nPrimera estimación."
ESTIMATION_2 = "## Estimación: App de academia\n\n### Desglose de tareas\n\nSegunda estimación."


def streamed(text: str, **kwargs) -> FakeAnthropicStream:
    """A fake Anthropic stream that sends `text` in three deltas."""
    third = max(1, len(text) // 3)
    deltas = [text[:third], text[third : 2 * third], text[2 * third :]]
    final = kwargs.pop("final", None) or anthropic_response(text)
    return FakeAnthropicStream(deltas, final, **kwargs)


@pytest.fixture(autouse=True)
def api(monkeypatch):
    """The chat's HTTP client is a TestClient on the real API app; the API reads its settings
    from the environment, as the tests arrange. Returns the responses it streamed."""
    responses: list = []

    class RecordingClient(TestClient):
        def stream(self, *args, **kwargs):
            context = super().stream(*args, **kwargs)

            class Recorder:
                def __enter__(self):
                    response = context.__enter__()
                    responses.append(response)
                    return response

                def __exit__(self, *exc):
                    return context.__exit__(*exc)

            return Recorder()

    monkeypatch.setattr(api_client, "make_http_client", lambda settings: RecordingClient(api_app))
    return responses


@pytest.fixture
def configured(monkeypatch):
    """A valid configuration from the environment (fake Anthropic key), as `.env` would give."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_KEY)


def run_app() -> AppTest:
    at = AppTest.from_file(str(APP_FILE), default_timeout=30)
    at.run()
    assert not at.exception, at.exception
    return at


def submit(at: AppTest, text: str) -> AppTest:
    """Write `text` in the form's description and press "Estimar"."""
    at.text_area(key="form_description").set_value(text)
    at.button(key="form_estimate").click().run()
    assert not at.exception, at.exception
    return at


def page_text(at: AppTest) -> str:
    """Every text the page shows: markdown, captions, titles, errors and warnings."""
    parts = [e.value for e in (*at.markdown, *at.caption, *at.title, *at.error, *at.warning)]
    return "\n".join(str(p) for p in parts)


def user_message(call: dict) -> str:
    _system, message = call["messages"]
    assert message["role"] == "user"
    return message["content"]


# --------------------------------------------------------------------------- rendering


def test_app_file_at_repo_root():
    assert APP_FILE.is_file()


def test_renders_without_configuration():
    # No .env and no key (the `isolated` fixture): the page still renders, no results.
    at = run_app()
    assert at.title[0].value == "Estimador de software (CAG)"
    assert len(at.text_area) == 1 and not at.chat_input
    assert len(at.chat_message) == 0
    assert not at.error


# --------------------------------------------------------------------------- estimating


def test_transcription_is_estimated_with_the_cag_prompt(configured, fake_anthropic):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)

    assert [m.name for m in at.chat_message] == ["user", "assistant"]
    assert TRANSCRIPTION_1 in at.chat_message[0].markdown[0].value
    assert at.chat_message[1].markdown[0].value == ESTIMATION_1

    (call,) = client.calls
    assert call["messages"][0]["content"][0]["text"] == llm_service.build_system_prompt()
    assert user_message(call) == llm_service.build_user_message(TRANSCRIPTION_1)


def test_second_transcription_is_independent(configured, fake_anthropic):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)
    client.result = streamed(ESTIMATION_2)
    at = submit(at, TRANSCRIPTION_2)

    # Both results stay on screen, newest first.
    assert [m.name for m in at.chat_message] == ["user", "assistant", "user", "assistant"]
    shown = [m.markdown[0].value for m in at.chat_message]
    assert TRANSCRIPTION_2 in shown[0] and shown[1] == ESTIMATION_2
    assert TRANSCRIPTION_1 in shown[2] and shown[3] == ESTIMATION_1

    # The second call carries only the second transcription.
    first, second = client.calls
    assert TRANSCRIPTION_1 in user_message(first)
    second_text = user_message(second)
    assert TRANSCRIPTION_2 in second_text
    assert TRANSCRIPTION_1 not in second_text and ESTIMATION_1 not in second_text


def test_new_session_starts_empty(configured, fake_anthropic):
    fake_anthropic(streamed(ESTIMATION_1))
    submit(run_app(), TRANSCRIPTION_1)
    assert len(run_app().chat_message) == 0


def test_answer_is_streamed_and_stored(configured, fake_anthropic, monkeypatch):
    fake = streamed(ESTIMATION_1)
    fake_anthropic(fake)
    written: list[list[str]] = []
    real_write_stream = streamlit.write_stream

    def recording_write_stream(stream, *args, **kwargs):
        chunks = list(stream)
        written.append(chunks)
        return real_write_stream(iter(chunks), *args, **kwargs)

    monkeypatch.setattr(streamlit, "write_stream", recording_write_stream)
    at = submit(run_app(), TRANSCRIPTION_1)
    assert written == [fake.deltas]  # rendered with st.write_stream, delta by delta
    at.run()  # a later rerun redraws the stored, complete estimation
    assert at.chat_message[1].markdown[0].value == ESTIMATION_1
    assert fake.closed


def test_interrupted_run_closes_the_response(configured, fake_anthropic, monkeypatch, api):
    # TestClient buffers the whole response, so the API's own cancellation (provider stream
    # closed, estimation_cancelled) is tested against a real server in test_estimate_stream.py;
    # here the chat must close the HTTP response, which is what makes the API stop.
    fake_anthropic(streamed(ESTIMATION_1))

    def interrupted_write_stream(stream, *args, **kwargs):
        next(iter(stream))  # the first delta is shown, then the user sends a new message
        raise StopException()

    monkeypatch.setattr(streamlit, "write_stream", interrupted_write_stream)
    at = submit(run_app(), TRANSCRIPTION_1)
    [response] = api
    assert response.is_closed
    monkeypatch.undo()
    at.run()
    # The transcription is not left unanswered: a note explains the interruption.
    (warning,) = at.chat_message[1].warning
    assert "interrumpida" in warning.value


def test_new_run_shows_unanswered_turn_as_interrupted(configured, fake_anthropic):
    # With fast reruns, a new message starts a new run in another thread while the old run is
    # still streaming: the old run has not recorded anything yet when the new one draws the
    # history. The new run must show the note itself, in the right place.
    fake_anthropic(streamed(ESTIMATION_2))
    at = AppTest.from_file(str(APP_FILE), default_timeout=30)
    at.session_state["turns"] = [{"transcription": TRANSCRIPTION_1, "reply": None}]
    at.run()
    at = submit(at, TRANSCRIPTION_2)

    # Newest first: the new estimation, then the unanswered turn with the note.
    assert [m.name for m in at.chat_message] == ["user", "assistant", "user", "assistant"]
    assert at.chat_message[1].markdown[0].value == ESTIMATION_2
    assert TRANSCRIPTION_1 in at.chat_message[2].markdown[0].value
    (warning,) = at.chat_message[3].warning
    assert "interrumpida" in warning.value


# --------------------------------------------------------------------------- validation


def test_too_short_is_rejected_without_llm_call(configured, fake_anthropic):
    client = fake_anthropic()
    at = submit(run_app(), "   Una web, por favor.   ")
    assert not client.calls
    (warning,) = at.chat_message[1].warning
    assert "al menos 50 caracteres" in warning.value


def test_too_long_is_rejected_without_llm_call(configured, fake_anthropic):
    client = fake_anthropic()
    at = submit(run_app(), "a" * (MAX_DESCRIPTION_CHARS + 1))
    assert not client.calls
    (warning,) = at.chat_message[1].warning
    assert "demasiado larga" in warning.value and "50.000" in warning.value


# --------------------------------------------------------------------------- errors


def test_missing_key_is_reported_without_llm_call(fake_anthropic):
    # The key is missing on the API side (the chat never reads keys): its 500 is explained.
    client = fake_anthropic()
    at = submit(run_app(), TRANSCRIPTION_1)
    assert not client.calls
    (error,) = at.chat_message[1].error
    assert "no está bien configurada" in error.value and "ANTHROPIC_API_KEY" in error.value


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [
        (529, "Vuelve a intentarlo"),  # overloaded: retryable
        (400, "Error del proveedor del LLM"),  # bad request: not retryable
    ],
)
def test_upstream_error_keeps_the_chat_usable(configured, fake_anthropic, status_code, expected):
    client = fake_anthropic(status_error(litellm.APIError, status_code))
    at = submit(run_app(), TRANSCRIPTION_1)
    (error,) = at.chat_message[1].error
    assert expected in error.value
    if status_code == 400:
        assert "Vuelve a intentarlo" not in error.value

    # The next transcription can be submitted and is estimated (shown first, newest first).
    client.result = streamed(ESTIMATION_2)
    at = submit(at, TRANSCRIPTION_2)
    assert at.chat_message[1].markdown[0].value == ESTIMATION_2
    # The earlier error is redrawn as an error after the rerun.
    assert at.chat_message[3].error


def test_error_partway_discards_the_partial_text(configured, fake_anthropic):
    error = status_error(litellm.InternalServerError, 529)
    fake = streamed(ESTIMATION_1, error=error, error_after=1)
    client = fake_anthropic(fake)
    at = submit(run_app(), TRANSCRIPTION_1)
    (shown_error,) = at.chat_message[1].error
    assert "Vuelve a intentarlo" in shown_error.value
    assert "Se ha descartado la estimación parcial" in shown_error.value
    assert fake.closed

    # After a rerun only the error remains in that reply.
    at.run()
    assert not at.chat_message[1].markdown and at.chat_message[1].error
    assert len(client.calls) == 1


def test_incomplete_estimation_is_an_error(configured, fake_anthropic):
    fake_anthropic(
        streamed(ESTIMATION_1, final=anthropic_response(ESTIMATION_1, stop_reason="max_tokens"))
    )
    at = submit(run_app(), TRANSCRIPTION_1)
    (error,) = at.chat_message[1].error
    assert "no devolvió una estimación completa" in error.value


def test_unsupported_provider_is_an_error(configured, monkeypatch, fake_anthropic):
    client = fake_anthropic()
    monkeypatch.setattr(llm_service, "PROVIDERS", {"openai": llm_service.PROVIDERS["openai"]})
    at = submit(run_app(), TRANSCRIPTION_1)
    assert not client.calls
    (error,) = at.chat_message[1].error
    assert "Configuración no soportada" in error.value


# --------------------------------------------------------------------------- secrecy


def test_errors_expose_neither_key_nor_transcription(configured, fake_anthropic, caplog):
    caplog.set_level(logging.DEBUG)
    fake_anthropic(status_error(litellm.APIError, 500, message="upstream exploded"))
    at = submit(run_app(), TRANSCRIPTION_1)

    errors = "\n".join(e.value for e in at.error)
    assert errors
    assert FAKE_ANTHROPIC_KEY not in errors and TRANSCRIPTION_1 not in errors
    assert FAKE_ANTHROPIC_KEY not in caplog.text and TRANSCRIPTION_1 not in caplog.text
    (failed,) = events(caplog, "ui_estimation_failed")
    assert failed["status_code"] == 503 and failed["partial"] is False
    assert failed["request_id"]  # the X-Request-ID the chat sent


def test_invalid_configuration_does_not_show_values(monkeypatch, fake_anthropic):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_KEY)
    monkeypatch.setenv("LLM_PROVIDER", "SECRET-VALUE")
    at = submit(run_app(), TRANSCRIPTION_1)
    text = page_text(at)
    assert "no está bien configurada" in text
    assert "SECRET-VALUE" not in text and FAKE_ANTHROPIC_KEY not in text


def test_source_contains_no_key():
    for path in (APP_FILE, REPO_ROOT / "api_client.py"):
        source = path.read_text()
        assert "sk-ant-" not in source and "sk-proj-" not in source, path
        assert "api_key" not in source.lower().replace(" ", ""), path  # no key read or held


# --------------------------------------------------------------------------- decoupling


def test_chat_imports_only_the_client_and_pure_modules():
    tree = ast.parse(APP_FILE.read_text())
    imported = {a.name for n in ast.walk(tree) if isinstance(n, ast.Import) for a in n.names}
    imported |= {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    app_modules = {name for name in imported if name.startswith("app")}
    assert app_modules == {"app.logging_config", "app.report", "app.schemas.limits"}
    assert "EstimationRequest" not in APP_FILE.read_text()  # the API validates


def test_chat_imports_do_not_load_the_service():
    # A fresh interpreter: the test process itself has the service loaded already.
    code = (
        "import sys, api_client, app.logging_config, app.report, app.schemas.limits\n"
        "loaded = [m for m in ('app.services.llm_service', 'app.config', 'app.model_catalog',"
        " 'litellm') if m in sys.modules]\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


# --------------------------------------------------------------------------- API unavailable


@pytest.fixture
def api_down(monkeypatch):
    """Nothing listens at the base URL: every request fails to connect."""

    def refuse(request):
        raise httpx.ConnectError("connection refused")

    monkeypatch.setattr(
        api_client,
        "make_http_client",
        lambda settings: httpx.Client(
            base_url=settings.estimator_api_base_url, transport=httpx.MockTransport(refuse)
        ),
    )


def test_page_renders_with_the_api_down(api_down):
    at = run_app()
    assert at.title[0].value == "Estimador de software (CAG)" and len(at.text_area) == 1
    assert at.button(key="form_estimate") and not at.main.selectbox  # no parameter selectors
    (warning,) = at.sidebar.warning
    assert "http://localhost:8000" in warning.value and "uv run uvicorn" in warning.value
    assert {t.label for t in at.sidebar.toggle} == {
        "Usar los ejemplos (CAG)",
        "Evaluar la estimación",
        "Usar caché",
    }
    assert [i.value for i in at.sidebar.info].count("No se ha podido cargar desde la API.") == 2


def test_message_while_the_api_is_down(api_down, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    monkeypatch.setenv("ESTIMATOR_API_BASE_URL", "http://api.test:9000")
    at = submit(run_app(), TRANSCRIPTION_1)
    (error,) = at.chat_message[1].error
    assert "no está disponible" in error.value and "http://api.test:9000" in error.value
    (failed,) = events(caplog, "ui_estimation_failed")
    assert failed["status_code"] is None and failed["reason"] == "unavailable"
    at = submit(at, TRANSCRIPTION_2)  # the chat stays usable
    assert [m.name for m in at.chat_message] == ["user", "assistant", "user", "assistant"]


def test_invalid_base_url(monkeypatch):
    monkeypatch.setenv("ESTIMATOR_API_BASE_URL", "localhost:8000/v1")
    at = submit(run_app(), TRANSCRIPTION_1)
    assert "`ESTIMATOR_API_BASE_URL` no es válida" in at.sidebar.warning[0].value
    (error,) = at.chat_message[1].error
    assert "ESTIMATOR_API_BASE_URL" in error.value


def test_api_keys_in_env_never_reach_the_chat(configured, fake_anthropic, monkeypatch):
    fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)
    assert FAKE_ANTHROPIC_KEY not in page_text(at)
    assert FAKE_ANTHROPIC_KEY not in repr(api_client.ChatSettings().model_dump())


# --------------------------------------------------------------------------- sidebar


def sidebar_text(at: AppTest) -> str:
    sb = at.sidebar
    parts = [e.value for e in (*sb.markdown, *sb.caption, *sb.subheader, *sb.warning, *sb.info)]
    parts += [c.value for c in sb.code]
    parts += [f"{m.label}={m.value}" for m in sb.metric]
    parts += [x.label for x in sb.expander]
    return "\n".join(str(p) for p in parts)


def metric_values(at: AppTest) -> dict[str, str]:
    return {m.label: m.value for m in at.sidebar.metric}


def test_sidebar_on_first_load(configured):
    at = run_app()
    text = sidebar_text(at)
    assert "anthropic" in text and "claude-haiku-4-5" in text
    (code,) = at.sidebar.code
    assert code.value == llm_service.build_system_prompt()
    examples = [x for x in at.sidebar.expander if not x.label.startswith("Ver el prompt")]
    selected = select_examples("v3", ProjectType.WEB_SAAS)  # default version and type
    assert len(examples) == len(selected) == 3
    assert f"Contexto CAG ({len(selected)} ejemplos)" in text
    (info,) = at.sidebar.info
    assert "Todavía no hay ninguna estimación" in info.value
    assert not at.sidebar.metric


def test_examples_shown_in_full(configured):
    at = run_app()
    examples = [x for x in at.sidebar.expander if not x.label.startswith("Ver el prompt")]
    for expander, example in zip(
        examples, select_examples("v3", ProjectType.WEB_SAAS), strict=True
    ):
        assert expander.caption[0].value == example.meeting_summary
        assert expander.markdown[0].value == example.estimation


def test_metrics_after_an_estimation(configured, fake_anthropic):
    final = anthropic_response(
        ESTIMATION_1, input_tokens=111, output_tokens=850, cache_read=6736, cache_write=0
    )
    fake_anthropic(streamed(ESTIMATION_1, final=final))
    at = submit(run_app(), TRANSCRIPTION_1)  # metrics shown in the run that streamed it

    values = metric_values(at)
    assert values["Tokens de entrada"] == "6.847"
    assert values["Tokens de salida"] == "850"
    cost = llm_service.estimate_cost_usd(
        "claude-haiku-4-5",
        input_tokens=111,
        output_tokens=850,
        cache_read_input_tokens=6736,
        cache_creation_input_tokens=0,
    )
    assert values["Coste"] == f"{cost:.4f} $".replace(".", ",")
    text = sidebar_text(at)
    assert "111 sin caché · 6.736 de caché · 0 escritos en caché" in text
    assert "Evaluación:" in text
    assert not at.sidebar.info


def test_response_time_in_seconds(configured, fake_anthropic):
    fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)
    (reply,) = [t["reply"] for t in at.session_state["turns"]]
    seconds = reply["metrics"]["llm_duration_ms"] / 1000
    expected = f"{seconds:.1f} s".replace(".", ",")
    assert metric_values(at)["Tiempo de respuesta"] == expected


def test_latest_estimation_wins(configured, fake_anthropic):
    client = fake_anthropic(
        streamed(ESTIMATION_1, final=anthropic_response(ESTIMATION_1, output_tokens=111))
    )
    at = submit(run_app(), TRANSCRIPTION_1)
    client.result = streamed(
        ESTIMATION_2, final=anthropic_response(ESTIMATION_2, output_tokens=2222)
    )
    at = submit(at, TRANSCRIPTION_2)
    assert metric_values(at)["Tokens de salida"] == "2.222"


def test_latest_turn_failed_keeps_previous_metrics(configured, fake_anthropic):
    client = fake_anthropic(
        streamed(ESTIMATION_1, final=anthropic_response(ESTIMATION_1, output_tokens=777))
    )
    at = submit(run_app(), TRANSCRIPTION_1)
    client.result = status_error(litellm.APIError, 529)
    at = submit(at, TRANSCRIPTION_2)
    assert "no produjo una estimación" in sidebar_text(at)
    assert metric_values(at)["Tokens de salida"] == "777"


def test_sidebar_with_invalid_configuration(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")  # no OPENAI_API_KEY
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_KEY)
    at = run_app()
    (warning,) = at.sidebar.warning
    assert "OPENAI_API_KEY" in warning.value
    # A misconfigured API answers 500 on every route: the context says it could not be loaded.
    assert not at.sidebar.code
    assert [i.value for i in at.sidebar.info].count("No se ha podido cargar desde la API.") == 2
    assert FAKE_ANTHROPIC_KEY not in sidebar_text(at)


def test_stored_metrics_summary(configured, fake_anthropic):
    fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)
    (turn,) = at.session_state["turns"]
    metrics = turn["reply"]["metrics"]
    assert set(metrics) == {
        "provider",
        "model",
        "input_tokens",
        "cache_read_input_tokens",
        "cache_creation_input_tokens",
        "output_tokens",
        "estimated_cost_usd",
        "llm_duration_ms",
        "first_token_ms",
        "use_examples",
        "prompt_version",
        "project_type",
        "detail_level",
        "output_format",
        "evaluate",
        "created_at",
        "score",
        "failed_checks",
        "cache_status",
        "cached_at",
        "saved_cost_usd",
        "fallback_from_provider",
        "fallback_from_model",
        "fallback_reason",
        "fallback_attempts",
    }
    assert metrics["evaluate"] is True and metrics["use_examples"] is True
    assert datetime.fromisoformat(metrics["created_at"]).tzinfo is not None
    dumped = json.dumps(metrics)  # serialisable for the reports
    assert TRANSCRIPTION_1 not in dumped and ESTIMATION_1 not in dumped
    assert FAKE_ANTHROPIC_KEY not in dumped
    assert FAKE_ANTHROPIC_KEY not in sidebar_text(at)


# --------------------------------------------------------------------------- options


def provider_select(at: AppTest):
    return at.sidebar.selectbox(key="opt_provider")


def model_select(at: AppTest):
    return at.sidebar.selectbox(key="opt_model")


@pytest.fixture
def both_keys(monkeypatch):
    """Anthropic configured, with the OpenAI key set too."""
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_OPENAI_KEY)


def test_option_defaults(configured):
    at = run_app()
    assert provider_select(at).options == ["anthropic"]
    assert provider_select(at).value == "anthropic"
    assert model_select(at).label == "Modelo"
    assert model_select(at).options == [
        "claude-haiku-4-5",
        "claude-haiku-5-5",
        "claude-sonnet-5-5",
        "claude-sonnet-5",
        "claude-opus-5-5",
    ]
    assert model_select(at).value == "claude-haiku-4-5"
    toggles = {t.label: t.value for t in at.sidebar.toggle}
    assert toggles == {
        "Usar los ejemplos (CAG)": True,
        "Evaluar la estimación": True,
        "Usar caché": True,
    }
    # /config never names key variables: a neutral hint instead.
    assert "Solo aparecen los proveedores con API key configurada en la API." in sidebar_text(at)
    assert "OPENAI_API_KEY" not in sidebar_text(at)


def test_only_the_configured_providers_models(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_OPENAI_KEY)
    at = run_app()
    assert provider_select(at).options == ["openai"]
    assert model_select(at).options == [
        "gpt-4o-mini",
        "gpt-6-luna",
        "gpt-6.2-sol",
        "gpt-6.1-sol",
        "gpt-6.2-astra",
    ]
    assert "ANTHROPIC_API_KEY" not in sidebar_text(at)
    assert FAKE_OPENAI_KEY not in sidebar_text(at)


def test_both_providers_available(both_keys):
    at = run_app()
    assert provider_select(at).options == ["anthropic", "openai"]
    assert provider_select(at).value == "anthropic"
    assert "Sin API key" not in sidebar_text(at)
    text = sidebar_text(at)
    assert FAKE_ANTHROPIC_KEY not in text and FAKE_OPENAI_KEY not in text


def test_provider_change_resets_the_model(both_keys):
    at = run_app()
    model_select(at).set_value("claude-haiku-5-5").run()
    provider_select(at).set_value("openai").run()
    assert not at.exception, at.exception
    assert model_select(at).options == [
        "gpt-4o-mini",
        "gpt-6-luna",
        "gpt-6.2-sol",
        "gpt-6.1-sol",
        "gpt-6.2-astra",
    ]
    assert model_select(at).value == "gpt-4o-mini"


def test_other_provider_applied(both_keys, fake_anthropic, fake_openai):
    anthropic_client = fake_anthropic(streamed(ESTIMATION_1))
    openai_client = fake_openai(FakeOpenAIStream(openai_chunks(["## Estimación", ": OpenAI"])))
    at = run_app()
    provider_select(at).set_value("openai").run()
    at = submit(at, TRANSCRIPTION_1)

    assert anthropic_client.calls == []
    (call,) = openai_client.calls
    assert call["model"] == "openai/gpt-4o-mini"
    assert at.chat_message[1].markdown[0].value == "## Estimación: OpenAI"
    metrics = at.session_state["turns"][0]["reply"]["metrics"]
    assert metrics["provider"] == "openai" and metrics["model"] == "gpt-4o-mini"


def test_options_reach_the_service(configured, fake_anthropic):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = run_app()
    model_select(at).set_value("claude-haiku-5-5")
    at.sidebar.toggle(key="opt_use_examples").set_value(False)
    at.sidebar.toggle(key="opt_evaluate").set_value(False)
    at.run()
    at = submit(at, TRANSCRIPTION_1)

    (call,) = client.calls
    assert call["model"] == "anthropic/claude-haiku-5-5"
    assert call["messages"][0]["content"][0]["text"] == llm_service.build_system_prompt(
        use_examples=False
    )
    metrics = at.session_state["turns"][0]["reply"]["metrics"]
    assert metrics["model"] == "claude-haiku-5-5"
    assert metrics["use_examples"] is False
    assert metrics["evaluate"] is False and metrics["score"] is None
    text = sidebar_text(at)
    assert "Sin ejemplos · Sin evaluar" in text
    assert "Evaluación: sin evaluar" in text


def test_prompt_follows_the_examples_option(configured):
    at = run_app()
    assert not at.sidebar.info[1:]  # only the "no estimation yet" note
    at.sidebar.toggle[0].set_value(False).run()
    (code,) = at.sidebar.code
    assert code.value == llm_service.build_system_prompt(use_examples=False)
    assert any("no se envían" in i.value for i in at.sidebar.info)
    assert any(x.label.startswith("Ver el prompt, sin ejemplos") for x in at.sidebar.expander)


def test_options_with_invalid_configuration(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "openai")  # no OPENAI_API_KEY
    at = run_app()
    assert not at.sidebar.selectbox  # neither provider nor model
    assert "OPENAI_API_KEY" in at.sidebar.warning[0].value
    assert len(at.sidebar.toggle) == 3


# --------------------------------------------------------------------------- reports


@pytest.fixture
def downloads(monkeypatch):
    """Record every st.download_button call of the app (AppTest does not expose the bytes)."""
    calls: list[dict] = []
    real = streamlit.download_button

    def recording(label, data, *args, **kwargs):
        calls.append({"label": label, "data": data, **kwargs})
        return real(label, data, *args, **kwargs)

    monkeypatch.setattr(streamlit, "download_button", recording)
    return calls


FILENAME = re.compile(r"estimacion-\d{8}-\d{6}-claude-haiku-4-5-con-ejemplos-evaluada\.html")


def test_report_button_after_the_stream_and_after_a_rerun(configured, fake_anthropic, downloads):
    fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)
    # Shown in the run that streamed the estimation...
    assert len(at.chat_message[1].get("download_button")) == 1
    (report,) = [c for c in downloads if c["label"] == "Descargar informe"]
    assert FILENAME.fullmatch(report["file_name"])
    assert report["on_click"] == "ignore" and report["mime"] == "text/html"
    assert ESTIMATION_1.splitlines()[0][3:] in report["data"]
    assert "<details>" in report["data"]

    # ...and when the conversation is redrawn.
    downloads.clear()
    at.run()
    assert len(at.chat_message[1].get("download_button")) == 1
    (report_again,) = [c for c in downloads if c["label"] == "Descargar informe"]
    assert report_again["file_name"] == report["file_name"]


def test_no_report_for_failed_turns(configured, fake_anthropic):
    fake_anthropic(status_error(litellm.APIError, 400))
    at = submit(run_app(), TRANSCRIPTION_1)
    at = submit(at, "demasiado corta")
    assert not [b for m in at.chat_message for b in m.get("download_button")]


def comparison_button(at: AppTest):
    (button,) = [b for b in at.sidebar.get("download_button") if b.label == "Descargar comparativa"]
    return button


def test_comparison_disabled_with_no_estimation(configured):
    at = run_app()
    assert comparison_button(at).proto.disabled
    assert at.sidebar.button(key="clear-history").disabled


def test_comparison_of_the_session(configured, fake_anthropic, downloads):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)
    client.result = status_error(litellm.APIError, 400)
    at = submit(at, TRANSCRIPTION_2)
    client.result = streamed(ESTIMATION_2)
    at = submit(at, TRANSCRIPTION_1)

    assert not comparison_button(at).proto.disabled
    comparison = [c for c in downloads if c["label"] == "Descargar comparativa"][-1]
    assert re.fullmatch(r"comparativa-\d{8}-\d{6}-2-estimaciones\.html", comparison["file_name"])
    html = comparison["data"]
    assert html.count('href="#estimacion-') == 2
    assert "1 turno sin estimación excluido" in html
    assert "2 estimaciones en la sesión" in sidebar_text(at)


def test_clear_history_keeps_the_options(configured, fake_anthropic):
    fake_anthropic(streamed(ESTIMATION_1))
    at = run_app()
    at.sidebar.toggle[1].set_value(False).run()
    at = submit(at, TRANSCRIPTION_1)
    assert len(at.chat_message) == 2

    at.sidebar.button(key="clear-history").click().run()
    assert not at.exception, at.exception
    assert len(at.chat_message) == 0
    assert at.session_state["turns"] == []
    assert "Todavía no hay ninguna estimación" in sidebar_text(at)
    assert comparison_button(at).proto.disabled
    assert at.sidebar.toggle[1].value is False
    assert model_select(at).value == "claude-haiku-4-5"


# --------------------------------------------------------------------------- response cache


@pytest.fixture
def with_cache(monkeypatch, configured):
    from helpers import FAKE_REDIS_PASSWORD, FAKE_REDIS_URL, install_fake_redis

    monkeypatch.setenv("REDIS_URL", FAKE_REDIS_URL)
    monkeypatch.setenv("REDIS_USERNAME", "estimador")
    monkeypatch.setenv("REDIS_PASSWORD", FAKE_REDIS_PASSWORD)
    return install_fake_redis(monkeypatch)


def test_cache_toggle_disabled_without_redis(configured):
    at = run_app()
    toggle = at.sidebar.toggle(key="opt_use_cache")
    assert toggle.value is True and toggle.disabled
    assert "define `REDIS_URL`" in sidebar_text(at)


def test_second_identical_message_comes_from_the_cache(with_cache, fake_anthropic):
    from helpers import FAKE_REDIS_PASSWORD

    client = fake_anthropic(streamed(ESTIMATION_1))
    at = run_app()
    assert not at.sidebar.toggle(key="opt_use_cache").disabled
    at = submit(at, TRANSCRIPTION_1)
    assert "Caché de respuestas: fallo" in sidebar_text(at)
    client.result = streamed(ESTIMATION_2)  # would differ if the LLM were called again
    at = submit(at, TRANSCRIPTION_1)

    assert len(client.calls) == 1
    assert at.chat_message[1].markdown[0].value == ESTIMATION_1.strip()  # newest first
    assert any("Desde caché" in c.value for c in at.chat_message[1].caption)
    metrics = at.session_state["turns"][1]["reply"]["metrics"]
    assert metrics["cache_status"] == "hit" and metrics["estimated_cost_usd"] == 0.0
    assert metrics["saved_cost_usd"] > 0 and metrics["cached_at"]
    text = sidebar_text(at)
    assert "Caché de respuestas: acierto" in text and "ahorrado" in text
    assert metric_values(at)["Tokens de entrada"] == "0"
    assert metric_values(at)["Tiempo de respuesta"] == "—"
    assert FAKE_REDIS_PASSWORD not in text


def test_cache_bypassed_from_the_toggle(with_cache, fake_anthropic):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)
    client.result = streamed(ESTIMATION_2)
    at.sidebar.toggle(key="opt_use_cache").set_value(False).run()
    at = submit(at, TRANSCRIPTION_1)
    assert at.session_state["turns"][1]["reply"]["metrics"]["cache_status"] == "bypass"
    at.sidebar.toggle(key="opt_use_cache").set_value(True).run()
    at = submit(at, TRANSCRIPTION_1)

    assert len(client.calls) == 2
    last = at.session_state["turns"][2]["reply"]
    assert last["metrics"]["cache_status"] == "hit"
    assert last["content"] == ESTIMATION_2.strip()


def test_cache_down_still_estimates(monkeypatch, configured, fake_anthropic):
    from helpers import FAKE_REDIS_URL, install_fake_redis

    monkeypatch.setenv("REDIS_URL", FAKE_REDIS_URL)
    install_fake_redis(monkeypatch, connected=False)
    fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)
    assert at.chat_message[1].markdown[0].value == ESTIMATION_1
    assert "Caché de respuestas: no disponible" in sidebar_text(at)


# --------------------------------------------------------------------------- provider fallback


@pytest.fixture
def ordered_providers(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_KEY)
    monkeypatch.setenv("OPENAI_API_KEY", FAKE_OPENAI_KEY)
    monkeypatch.setenv("LLM_PROVIDERS", "anthropic,openai")


def test_fallback_order_in_the_options(ordered_providers):
    at = run_app()
    assert "Respaldo: openai · gpt-4o-mini" in sidebar_text(at)
    provider_select(at).set_value("openai").run()
    assert "Respaldo: anthropic · claude-haiku-4-5" in sidebar_text(at)


def test_no_fallback_configured_caption(configured):
    assert "define `LLM_PROVIDERS`" in sidebar_text(run_app())


def test_answer_from_the_fallback(ordered_providers, fake_anthropic, fake_openai):
    fake_anthropic(status_error(litellm.APIError, 529))
    fake_openai(FakeOpenAIStream(openai_chunks(["## Estimación", ": respaldo"])))
    at = submit(run_app(), TRANSCRIPTION_1)
    reply = at.chat_message[1]
    assert reply.markdown[0].value == "## Estimación: respaldo"
    assert any("Respondida por openai · gpt-4o-mini" in c.value for c in reply.caption)
    metrics = at.session_state["turns"][0]["reply"]["metrics"]
    assert metrics["provider"] == "openai" and metrics["fallback_from_provider"] == "anthropic"
    assert metrics["fallback_reason"] == "server_error"
    assert "Respondida por openai · gpt-4o-mini" in sidebar_text(at)


def test_gemini_offered_and_used(monkeypatch, fake_gemini):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_KEY)
    monkeypatch.setenv("GEMINI_API_KEY", "AIza-test-FAKE-KEY-0004")
    monkeypatch.setenv("GEMINI_MODELS", "gemini-4-hydrogen,gemini-3.5-flash-lite")
    client = fake_gemini(FakeGeminiStream(gemini_chunks(["## Estimación", ": Gemini"])))
    at = run_app()
    assert provider_select(at).options == ["anthropic", "gemini"]
    provider_select(at).set_value("gemini").run()
    assert model_select(at).options == ["gemini-4-hydrogen", "gemini-3.5-flash-lite"]
    at = submit(at, TRANSCRIPTION_1)
    assert client.calls[0]["model"] == "gemini/gemini-4-hydrogen"
    assert at.chat_message[1].markdown[0].value == "## Estimación: Gemini"
    assert "gemini" in sidebar_text(at)


# --------------------------------------------------------------------------- estimation form

NARRATIVE = PromptParameters(ProjectType.ECOMMERCE, DetailLevel.SUMMARY, OutputFormat.NARRATIVE)


def form_select(at: AppTest, name: str):
    return at.selectbox(key=f"form_{name}")


def choose(at: AppTest, **values: str) -> AppTest:
    for name, value in values.items():
        form_select(at, name).set_value(value)
    return at


def prompt_caption(at: AppTest) -> str:
    return next(c.value for c in at.sidebar.caption if c.value.startswith("Para:"))


def test_form_on_first_load(configured):
    at = run_app()
    assert not at.chat_input
    assert at.text_area(key="form_description").label == "Descripción del proyecto"
    assert at.text_area(key="form_description").value == ""
    assert [s.label for s in at.main.selectbox] == [
        "Tipo de proyecto",
        "Nivel de detalle",
        "Formato de salida",
        "Versión del prompt",
    ]
    assert form_select(at, "prompt_version").value == "v3"
    assert form_select(at, "prompt_version").options == ["v1", "v2", "v3"]
    assert [
        form_select(at, n).value for n in ("project_type", "detail_level", "output_format")
    ] == [
        "web_saas",
        "detailed",
        "phases_table",
    ]
    assert form_select(at, "project_type").options == [
        "App móvil",
        "SaaS web",
        "Herramienta interna",
        "Pipeline de datos",
        "Web corporativa",
        "Tienda online",
    ]
    assert at.button(key="form_estimate").label == "Estimar"
    assert at.button(key="form_preview").label == "Ver prompt"
    # The prompt parameters are in the form, not in the sidebar.
    assert [s.label for s in at.sidebar.selectbox] == ["Proveedor", "Modelo"]
    assert prompt_caption(at).startswith("Para: SaaS web · Detallado · Tabla de tareas por fases")


def test_estimate_with_the_selected_parameters(configured, fake_anthropic):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = choose(
        run_app(), project_type="ecommerce", detail_level="summary", output_format="narrative"
    )
    at = submit(at, TRANSCRIPTION_1)

    (call,) = client.calls
    system = call["messages"][0]["content"][0]["text"]
    assert system == llm_service.build_system_prompt(True, NARRATIVE)
    assert TRANSCRIPTION_1 in user_message(call)
    turn = at.session_state["turns"][0]
    assert turn["parameters"] == {
        "project_type": "ecommerce",
        "detail_level": "summary",
        "output_format": "narrative",
        "prompt_version": "v3",
    }
    metrics = turn["reply"]["metrics"]
    assert (metrics["project_type"], metrics["output_format"], metrics["prompt_version"]) == (
        "ecommerce",
        "narrative",
        "v3",
    )
    # The text stays in the form, and the sidebar shows the prompt that was sent.
    assert at.text_area(key="form_description").value == TRANSCRIPTION_1
    (code,) = at.sidebar.code
    assert code.value == system
    assert "Tienda online · Resumen · Narrativo" in prompt_caption(at)
    assert "Tienda online · Resumen · Narrativo" in at.chat_message[0].caption[0].value


def test_preview_refreshes_the_prompt_without_estimating(configured, fake_anthropic):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = choose(run_app(), output_format="narrative")
    at.text_area(key="form_description").set_value(TRANSCRIPTION_1)
    at.button(key="form_preview").click().run()

    assert not at.exception and client.calls == []
    assert at.session_state["turns"] == [] and not at.chat_message
    chosen = PromptParameters(ProjectType.WEB_SAAS, DetailLevel.DETAILED, OutputFormat.NARRATIVE)
    (code,) = at.sidebar.code
    assert code.value == llm_service.build_system_prompt(True, chosen)
    assert "Narrativo" in prompt_caption(at)


def test_sidebar_prompt_waits_for_a_submission(configured):
    # Inside a form, a selector change does not rerun the app: the prompt keeps the last one.
    at = run_app()
    form_select(at, "output_format").set_value("narrative")
    (code,) = at.sidebar.code
    assert code.value == llm_service.build_system_prompt(True)


def test_form_without_the_configuration_sends_the_defaults(configured, fake_anthropic, monkeypatch):
    client = fake_anthropic(streamed(ESTIMATION_1))

    def no_config(self):
        raise api_client.ApiUnavailable(self.base_url)

    monkeypatch.setattr(api_client.EstimatorClient, "config", no_config)
    at = run_app()
    assert not at.main.selectbox  # no parameter selectors
    at = submit(at, TRANSCRIPTION_1)
    (call,) = client.calls
    assert call["messages"][0]["content"][0]["text"] == llm_service.build_system_prompt(True)


def test_results_newest_first_with_their_parameters(configured, fake_anthropic):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)
    client.result = streamed(ESTIMATION_2)
    at = submit(choose(at, output_format="line_items"), TRANSCRIPTION_2)

    users = [m for m in at.chat_message if m.name == "user"]
    assert TRANSCRIPTION_2 in users[0].markdown[0].value
    assert "Lista de partidas" in users[0].caption[0].value
    assert TRANSCRIPTION_1 in users[1].markdown[0].value
    assert "Tabla de tareas por fases" in users[1].caption[0].value


# --------------------------------------------------------------------------- prompt version


def test_version_chosen_in_the_form(configured, fake_anthropic):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = run_app()
    form_select(at, "prompt_version").set_value("v2")
    at = submit(at, TRANSCRIPTION_1)
    (call,) = client.calls
    assert call["messages"][0]["content"][0]["text"] == llm_service.build_system_prompt(
        True, DEFAULT_PROMPT_PARAMETERS, "v2"
    )
    metrics = at.session_state["turns"][0]["reply"]["metrics"]
    assert metrics["prompt_version"] == "v2"
    assert "prompt v2" in at.chat_message[0].caption[0].value


def test_preview_follows_the_version_and_the_type(configured, fake_anthropic):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = choose(run_app(), project_type="mobile_app")
    at.button(key="form_preview").click().run()
    assert client.calls == []
    examples = [x for x in at.sidebar.expander if not x.label.startswith("Ver el prompt")]
    mobile = select_examples("v3", ProjectType.MOBILE_APP)
    assert [x.caption[0].value for x in examples] == [e.meeting_summary for e in mobile]
    assert all(x.label.endswith("· App móvil") for x in examples)
    assert "App móvil" in prompt_caption(at) and "prompt v3" in prompt_caption(at)

    form_select(at, "prompt_version").set_value("v2")
    at.button(key="form_preview").click().run()
    examples = [x for x in at.sidebar.expander if not x.label.startswith("Ver el prompt")]
    assert len(examples) == 7 and "prompt v2" in prompt_caption(at)
