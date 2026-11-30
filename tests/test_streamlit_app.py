"""Streamlit chat UI (spec: streamlit-chat), run offline with AppTest and fake LLM clients."""

import logging

import anthropic
import pytest
import streamlit
from streamlit.runtime.scriptrunner_utils.exceptions import StopException
from streamlit.testing.v1 import AppTest

from app.schemas.estimation import MAX_TRANSCRIPTION_CHARS
from app.services import llm_service
from helpers import (
    FAKE_ANTHROPIC_KEY,
    REPO_ROOT,
    FakeAnthropicStream,
    anthropic_response,
    events,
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
    at.chat_input[0].set_value(text).run()
    assert not at.exception, at.exception
    return at


def page_text(at: AppTest) -> str:
    """Every text the page shows: markdown, captions, titles, errors and warnings."""
    parts = [e.value for e in (*at.markdown, *at.caption, *at.title, *at.error, *at.warning)]
    return "\n".join(str(p) for p in parts)


def user_message(call: dict) -> str:
    (message,) = call["messages"]
    assert message["role"] == "user"
    return message["content"]


# --------------------------------------------------------------------------- rendering


def test_app_file_at_repo_root():
    assert APP_FILE.is_file()


def test_renders_without_configuration():
    # No .env and no key (the `isolated` fixture): the page still renders, chat empty.
    at = run_app()
    assert at.title[0].value == "Estimador de software (CAG)"
    assert len(at.chat_input) == 1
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
    assert call["system"][0]["text"] == llm_service.build_system_prompt()
    assert user_message(call) == llm_service.build_user_message(TRANSCRIPTION_1)


def test_second_transcription_is_independent(configured, fake_anthropic):
    client = fake_anthropic(streamed(ESTIMATION_1))
    at = submit(run_app(), TRANSCRIPTION_1)
    client.result = streamed(ESTIMATION_2)
    at = submit(at, TRANSCRIPTION_2)

    # Both exchanges stay on screen, in order.
    assert [m.name for m in at.chat_message] == ["user", "assistant", "user", "assistant"]
    shown = [m.markdown[0].value for m in at.chat_message]
    assert TRANSCRIPTION_1 in shown[0] and shown[1] == ESTIMATION_1
    assert TRANSCRIPTION_2 in shown[2] and shown[3] == ESTIMATION_2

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


def test_interrupted_run_closes_the_stream(configured, fake_anthropic, monkeypatch, caplog):
    caplog.set_level(logging.INFO)
    fake = streamed(ESTIMATION_1)
    fake_anthropic(fake)

    def interrupted_write_stream(stream, *args, **kwargs):
        next(iter(stream))  # the first delta is shown, then the user sends a new message
        raise StopException()

    monkeypatch.setattr(streamlit, "write_stream", interrupted_write_stream)
    at = submit(run_app(), TRANSCRIPTION_1)
    assert fake.closed
    [cancelled] = events(caplog, "estimation_cancelled")
    assert cancelled["output_chars"] == len(fake.deltas[0])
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

    assert [m.name for m in at.chat_message] == ["user", "assistant", "user", "assistant"]
    assert TRANSCRIPTION_1 in at.chat_message[0].markdown[0].value
    (warning,) = at.chat_message[1].warning
    assert "interrumpida" in warning.value
    assert at.chat_message[3].markdown[0].value == ESTIMATION_2


# --------------------------------------------------------------------------- validation


def test_too_short_is_rejected_without_llm_call(configured, fake_anthropic):
    client = fake_anthropic()
    at = submit(run_app(), "   Una web, por favor.   ")
    assert not client.calls
    (warning,) = at.chat_message[1].warning
    assert "al menos 50 caracteres" in warning.value


def test_too_long_is_rejected_without_llm_call(configured, fake_anthropic):
    client = fake_anthropic()
    at = submit(run_app(), "a" * (MAX_TRANSCRIPTION_CHARS + 1))
    assert not client.calls
    (warning,) = at.chat_message[1].warning
    assert "demasiado larga" in warning.value and "50.000" in warning.value


# --------------------------------------------------------------------------- errors


def test_missing_key_is_reported_without_llm_call(fake_anthropic):
    client = fake_anthropic()
    at = submit(run_app(), TRANSCRIPTION_1)
    assert not client.calls
    (error,) = at.chat_message[1].error
    assert "Configuración no válida" in error.value and "ANTHROPIC_API_KEY" in error.value


@pytest.mark.parametrize(
    ("status_code", "expected"),
    [
        (529, "Vuelve a intentarlo"),  # overloaded: retryable
        (400, "Error del proveedor del LLM"),  # bad request: not retryable
    ],
)
def test_upstream_error_keeps_the_chat_usable(configured, fake_anthropic, status_code, expected):
    client = fake_anthropic(status_error(anthropic.APIStatusError, status_code))
    at = submit(run_app(), TRANSCRIPTION_1)
    (error,) = at.chat_message[1].error
    assert expected in error.value
    if status_code == 400:
        assert "Vuelve a intentarlo" not in error.value

    # The next transcription can be submitted and is estimated.
    client.result = streamed(ESTIMATION_2)
    at = submit(at, TRANSCRIPTION_2)
    assert at.chat_message[3].markdown[0].value == ESTIMATION_2
    # The earlier error is redrawn as an error after the rerun.
    assert at.chat_message[1].error


def test_error_partway_discards_the_partial_text(configured, fake_anthropic):
    error = status_error(anthropic.InternalServerError, 529)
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
    fake_anthropic(status_error(anthropic.APIStatusError, 500, message="upstream exploded"))
    at = submit(run_app(), TRANSCRIPTION_1)

    errors = "\n".join(e.value for e in at.error)
    assert errors
    assert FAKE_ANTHROPIC_KEY not in errors and TRANSCRIPTION_1 not in errors
    assert FAKE_ANTHROPIC_KEY not in caplog.text and TRANSCRIPTION_1 not in caplog.text
    (failed,) = events(caplog, "ui_estimation_failed")
    assert failed["error_type"] == "LLMUpstreamError"


def test_invalid_configuration_does_not_show_values(monkeypatch, fake_anthropic):
    monkeypatch.setenv("ANTHROPIC_API_KEY", FAKE_ANTHROPIC_KEY)
    monkeypatch.setenv("LLM_PROVIDER", "SECRET-VALUE")
    at = submit(run_app(), TRANSCRIPTION_1)
    text = page_text(at)
    assert "Configuración no válida" in text
    assert "SECRET-VALUE" not in text and FAKE_ANTHROPIC_KEY not in text


def test_source_contains_no_key():
    source = APP_FILE.read_text()
    assert "sk-ant-" not in source and "sk-proj-" not in source
    assert "api_key=" not in source.replace(" ", "")
