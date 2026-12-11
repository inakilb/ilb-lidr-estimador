"""Response cache (spec: response-cache), with an in-memory fakeredis server: no real Redis."""

import json
import logging

import litellm
import pytest
import redis
from pydantic import SecretStr

import app.services.llm_service as svc
from app.schemas.parameters import (
    DEFAULT_PROMPT_PARAMETERS,
    DetailLevel,
    OutputFormat,
    ProjectType,
    PromptParameters,
)
from app.services import cache
from helpers import (
    FAKE_ANTHROPIC_KEY,
    FAKE_OPENAI_KEY,
    FAKE_REDIS_PASSWORD,
    FAKE_REDIS_URL,
    FakeAnthropicStream,
    anthropic_response,
    events,
    install_fake_redis,
    make_settings,
)

TRANSCRIPTION = "Necesitamos una web corporativa con blog, formulario y área de clientes."
OTHER = "Necesitamos una app móvil para reservar pistas de pádel, con pagos y avisos."
FIRST = "## Estimación: Web corporativa\n\n### Desglose de tareas\n\nPrimera versión."
SECOND = "## Estimación: Web corporativa\n\n### Desglose de tareas\n\nSegunda versión."


def cached_settings(**overrides):
    values = {
        "redis_url": FAKE_REDIS_URL,
        "redis_username": "estimador",
        "redis_password": SecretStr(FAKE_REDIS_PASSWORD),
    }
    values.update(overrides)
    return make_settings(**values)


@pytest.fixture
def redis_fake(monkeypatch):
    return install_fake_redis(monkeypatch)


def stored_entries(client) -> dict[str, dict]:
    return {key: json.loads(client.get(key)) for key in client.keys("estimation:*")}


# --------------------------------------------------------------------------- key


def key_for(
    description=TRANSCRIPTION,
    settings=None,
    use_examples=True,
    parameters=DEFAULT_PROMPT_PARAMETERS,
    prompt_version="v3",
):
    return svc._request_cache_key(
        description, settings or make_settings(), use_examples, parameters, prompt_version
    )


def test_key_format_and_stability():
    key = key_for()
    assert key.startswith("estimation:v1:") and len(key) == len("estimation:v1:") + 64
    assert key == key_for()


def test_key_changes_with_everything_sent_to_the_llm():
    base = key_for()
    openai = make_settings(
        llm_provider="openai", openai_api_key=SecretStr(FAKE_OPENAI_KEY), anthropic_api_key=None
    )
    assert key_for(OTHER) != base
    assert key_for(use_examples=False) != base
    assert key_for(settings=make_settings(llm_model="claude-haiku-5-5")) != base
    assert key_for(settings=openai) != base
    for changed in (
        PromptParameters(ProjectType.ECOMMERCE, DetailLevel.DETAILED, OutputFormat.PHASES_TABLE),
        PromptParameters(ProjectType.WEB_SAAS, DetailLevel.SUMMARY, OutputFormat.PHASES_TABLE),
        PromptParameters(ProjectType.WEB_SAAS, DetailLevel.DETAILED, OutputFormat.NARRATIVE),
    ):
        assert key_for(parameters=changed) != base


def test_key_ignores_evaluate_and_use_cache(redis_fake, fake_anthropic):
    fake_anthropic(anthropic_response(FIRST))
    settings = cached_settings()
    svc.generate_estimation(TRANSCRIPTION, settings, evaluate=True)
    svc.generate_estimation(TRANSCRIPTION, settings, evaluate=False)
    svc.generate_estimation(TRANSCRIPTION, settings, use_cache=False)
    assert len(stored_entries(redis_fake)) == 1


def test_prompt_edit_changes_the_key(monkeypatch):
    before = key_for()
    edited = svc.render_system_prompt(True) + "\n- One more rule."
    monkeypatch.setattr(svc, "render_system_prompt", lambda *args, **kwargs: edited)
    svc.build_system_prompt.cache_clear()
    assert key_for() != before


# --------------------------------------------------------------------------- miss and hit


def test_miss_calls_and_stores_the_entry(redis_fake, fake_anthropic):
    client = fake_anthropic(anthropic_response(FIRST))
    result = svc.generate_estimation(TRANSCRIPTION, cached_settings(cache_ttl_seconds=600))

    assert len(client.calls) == 1 and result.cache_status == "miss"
    assert result.input_tokens == 300 and result.estimated_cost_usd > 0
    ((key, entry),) = stored_entries(redis_fake).items()
    assert entry["estimation"] == FIRST
    assert (entry["input_tokens"], entry["output_tokens"]) == (300, 1500)
    assert entry["estimated_cost_usd"] == result.estimated_cost_usd
    assert entry["provider"] == "anthropic" and entry["model"] == "claude-haiku-4-5"
    assert entry["cached_at"].endswith("+00:00")
    assert "evaluation" not in entry
    assert TRANSCRIPTION not in redis_fake.get(key)
    assert 590 <= redis_fake.ttl(key) <= 600


def test_hit_makes_no_call_and_costs_nothing(redis_fake, fake_anthropic):
    client = fake_anthropic(anthropic_response(FIRST))
    settings = cached_settings()
    first = svc.generate_estimation(TRANSCRIPTION, settings)
    second = svc.generate_estimation(TRANSCRIPTION, settings)

    assert len(client.calls) == 1
    assert second.cache_status == "hit" and second.estimation == FIRST
    assert (second.input_tokens, second.output_tokens) == (0, 0)
    assert (second.cache_read_input_tokens, second.cache_creation_input_tokens) == (0, 0)
    assert second.estimated_cost_usd == 0.0 and second.llm_duration_ms is None
    saved = second.cache_saved
    assert saved.input_tokens == first.input_tokens
    assert saved.cache_read_input_tokens == first.cache_read_input_tokens
    assert saved.estimated_cost_usd == first.estimated_cost_usd
    assert saved.llm_duration_ms == first.llm_duration_ms
    assert first.cache_saved is None


def test_one_entry_serves_both_evaluate_values(redis_fake, fake_anthropic):
    fake_anthropic(anthropic_response(FIRST))
    settings = cached_settings()
    svc.generate_estimation(TRANSCRIPTION, settings, evaluate=True)
    not_evaluated = svc.generate_estimation(TRANSCRIPTION, settings, evaluate=False)
    evaluated = svc.generate_estimation(TRANSCRIPTION, settings, evaluate=True)
    assert not_evaluated.cache_status == "hit" and not_evaluated.evaluation is None
    assert evaluated.cache_status == "hit" and evaluated.evaluation is not None
    assert evaluated.estimation == not_evaluated.estimation == FIRST


def test_bypass_calls_and_overwrites(redis_fake, fake_anthropic):
    client = fake_anthropic(anthropic_response(FIRST))
    settings = cached_settings()
    svc.generate_estimation(TRANSCRIPTION, settings)
    client.result = anthropic_response(SECOND)
    bypassed = svc.generate_estimation(TRANSCRIPTION, settings, use_cache=False)
    again = svc.generate_estimation(TRANSCRIPTION, settings)

    assert len(client.calls) == 2
    assert bypassed.cache_status == "bypass" and bypassed.estimation == SECOND
    assert bypassed.input_tokens == 300  # a real call: real usage
    assert again.cache_status == "hit" and again.estimation == SECOND
    assert len(stored_entries(redis_fake)) == 1


def test_disabled_without_url_creates_no_client(redis_fake, fake_anthropic):
    fake_anthropic(anthropic_response(FIRST))
    result = svc.generate_estimation(TRANSCRIPTION, make_settings())
    assert result.cache_status == "disabled" and result.cache_saved is None
    assert redis_fake.connections == []
    assert cache.get_cache(make_settings()) is None


def test_credentials_passed_apart_from_the_url(redis_fake):
    cache.get_cache(cached_settings()).ping()
    (connection,) = redis_fake.connections
    assert connection["url"] == FAKE_REDIS_URL
    assert connection["username"] == "estimador"
    assert connection["password"] == FAKE_REDIS_PASSWORD
    assert connection["socket_timeout"] == connection["socket_connect_timeout"] == 0.5


# --------------------------------------------------------------------------- fail open


def test_redis_down_fails_open_with_one_attempt(monkeypatch, fake_anthropic, caplog):
    install_fake_redis(monkeypatch, connected=False)
    client = fake_anthropic(anthropic_response(FIRST))
    with caplog.at_level(logging.DEBUG):
        result = svc.generate_estimation(TRANSCRIPTION, cached_settings())

    assert result.cache_status == "unavailable" and result.estimation == FIRST
    assert len(client.calls) == 1
    (event,) = events(caplog, "cache_unavailable")  # get failed; set not attempted
    assert event["operation"] == "get" and event["error_type"] == "ConnectionError"
    text = caplog.text
    assert FAKE_REDIS_PASSWORD not in text and FAKE_REDIS_URL not in text


def test_failed_write_reports_unavailable(redis_fake, fake_anthropic, monkeypatch, caplog):
    fake_anthropic(anthropic_response(FIRST))

    def broken_set(*args, **kwargs):
        raise redis.exceptions.NoPermissionError("no permission")

    monkeypatch.setattr(redis_fake, "set", broken_set)
    with caplog.at_level(logging.DEBUG):
        result = svc.generate_estimation(TRANSCRIPTION, cached_settings())
    assert result.cache_status == "unavailable" and result.estimation == FIRST
    (event,) = events(caplog, "cache_unavailable")
    assert event["operation"] == "set" and event["error_type"] == "NoPermissionError"


def test_unreadable_entry_is_a_miss(redis_fake, fake_anthropic):
    client = fake_anthropic(anthropic_response(FIRST))
    settings = cached_settings()
    redis_fake.set(
        svc._request_cache_key(TRANSCRIPTION, settings, True, DEFAULT_PROMPT_PARAMETERS, "v3"),
        "not json",
    )
    result = svc.generate_estimation(TRANSCRIPTION, settings)
    assert result.cache_status == "miss" and len(client.calls) == 1


# --------------------------------------------------------------------------- what is never stored


def test_incomplete_answer_not_stored(redis_fake, fake_anthropic):
    fake_anthropic(anthropic_response(FIRST, stop_reason="max_tokens"))
    with pytest.raises(svc.IncompleteEstimationError):
        svc.generate_estimation(TRANSCRIPTION, cached_settings())
    assert stored_entries(redis_fake) == {}


def test_refusal_is_stored(redis_fake, fake_anthropic):
    refusal = "No es posible estimar este texto: no describe ningún proyecto de software."
    fake_anthropic(anthropic_response(refusal))
    result = svc.generate_estimation(TRANSCRIPTION, cached_settings())
    assert result.evaluation.is_estimation is False
    assert [e["estimation"] for e in stored_entries(redis_fake).values()] == [refusal]


# --------------------------------------------------------------------------- streaming

DELTAS = ["## Estimación", ": Web corporativa\n\n", "### Desglose de tareas\n..."]


def anthropic_stream(text_deltas=DELTAS, **kwargs):
    return FakeAnthropicStream(text_deltas, anthropic_response("".join(text_deltas)), **kwargs)


def test_streamed_miss_is_stored_at_the_end(redis_fake, fake_anthropic):
    fake_anthropic(anthropic_stream())
    stream = svc.stream_estimation(TRANSCRIPTION, cached_settings())
    assert list(stream) == DELTAS
    assert stream.result.cache_status == "miss"
    (entry,) = stored_entries(redis_fake).values()
    assert entry["estimation"] == "".join(DELTAS).strip()
    assert entry["first_token_ms"] is not None


def test_streamed_hit_is_one_delta(redis_fake, fake_anthropic):
    client = fake_anthropic(anthropic_stream())
    settings = cached_settings()
    list(svc.stream_estimation(TRANSCRIPTION, settings))
    stream = svc.stream_estimation(TRANSCRIPTION, settings)
    assert list(stream) == ["".join(DELTAS).strip()]
    assert len(client.calls) == 1
    result = stream.result
    assert result.cache_status == "hit" and result.estimated_cost_usd == 0.0
    assert result.first_token_ms is not None and result.llm_duration_ms is None


def test_cancelled_stream_not_stored(redis_fake, fake_anthropic):
    fake = anthropic_stream()
    fake_anthropic(fake)
    stream = svc.stream_estimation(TRANSCRIPTION, cached_settings())
    next(stream)
    stream.close()
    assert fake.closed
    assert stored_entries(redis_fake) == {}


def test_streamed_lookup_happens_eagerly(monkeypatch, fake_anthropic, caplog):
    install_fake_redis(monkeypatch, connected=False)
    fake_anthropic(anthropic_stream())
    with caplog.at_level(logging.DEBUG):
        svc.stream_estimation(TRANSCRIPTION, cached_settings())  # not iterated
    assert events(caplog, "cache_unavailable")


# --------------------------------------------------------------------------- logs


def test_cache_events(redis_fake, fake_anthropic, caplog):
    fake_anthropic(anthropic_response(FIRST))
    settings = cached_settings()
    with caplog.at_level(logging.DEBUG):
        svc.generate_estimation(TRANSCRIPTION, settings)
        svc.generate_estimation(TRANSCRIPTION, settings)
        svc.generate_estimation(TRANSCRIPTION, settings, use_cache=False)

    generated = events(caplog, "estimation_generated")
    assert [e["response_cache"] for e in generated] == ["miss", "bypass"]
    assert len(events(caplog, "cache_miss")) == 1
    stored = events(caplog, "cache_stored")
    assert [e["bypass"] for e in stored] == [False, True]
    (hit,) = events(caplog, "cache_hit")
    assert hit["provider"] == "anthropic" and hit["model"] == "claude-haiku-4-5"
    assert hit["saved_cost_usd"] > 0 and hit["streamed"] is False
    assert len(hit["key_prefix"]) == 16
    text = caplog.text
    for secret in (TRANSCRIPTION, FAKE_REDIS_PASSWORD, FAKE_REDIS_URL, FAKE_ANTHROPIC_KEY):
        assert secret not in text
    full_key = svc._request_cache_key(
        TRANSCRIPTION, settings, True, DEFAULT_PROMPT_PARAMETERS, "v3"
    )
    assert full_key not in text


# --------------------------------------------------------------------------- provider fallback


def fallback_settings(**overrides):
    from helpers import FAKE_OPENAI_KEY

    return cached_settings(
        llm_providers=["anthropic", "openai"],
        openai_api_key=SecretStr(FAKE_OPENAI_KEY),
        **overrides,
    )


def test_fallback_answer_stored_under_the_answering_provider(
    redis_fake, fake_anthropic, fake_openai
):
    anthropic_client = fake_anthropic(_overloaded())
    fake_openai()
    settings = fallback_settings()
    result = svc.generate_estimation(TRANSCRIPTION, settings)
    assert result.provider == "openai" and result.cache_status == "miss"

    openai_key = svc._request_cache_key(
        TRANSCRIPTION,
        settings.model_copy(update={"llm_provider": "openai", "llm_model": "gpt-4o-mini"}),
        True,
        DEFAULT_PROMPT_PARAMETERS,
        "v3",
    )
    anthropic_key = svc._request_cache_key(
        TRANSCRIPTION, settings, True, DEFAULT_PROMPT_PARAMETERS, "v3"
    )
    assert set(stored_entries(redis_fake)) == {openai_key}
    assert anthropic_key not in stored_entries(redis_fake)

    # The next identical request tries Anthropic first again.
    anthropic_client.result = anthropic_response(FIRST)
    again = svc.generate_estimation(TRANSCRIPTION, settings)
    assert again.provider == "anthropic" and again.fallback is None
    assert len(anthropic_client.calls) == 2


def test_fallback_served_from_the_cache(redis_fake, fake_anthropic, fake_openai):
    fake_anthropic(_overloaded())
    openai_client = fake_openai()
    settings = fallback_settings()
    svc.generate_estimation(TRANSCRIPTION, settings, provider="openai")  # stores OpenAI's entry
    result = svc.generate_estimation(TRANSCRIPTION, settings)  # Anthropic fails -> cached OpenAI
    assert len(openai_client.calls) == 1
    assert result.cache_status == "hit" and result.estimated_cost_usd == 0.0
    assert result.provider == "openai" and result.fallback.requested_provider == "anthropic"


def _overloaded():
    from helpers import status_error

    return status_error(litellm.APIError, 529)


def test_hit_echoes_the_prompt_parameters(redis_fake, fake_anthropic):
    client = fake_anthropic(anthropic_response(FIRST))
    chosen = PromptParameters(ProjectType.WEBSITE, DetailLevel.MEDIUM, OutputFormat.PHASES_TABLE)
    settings = cached_settings()
    svc.generate_estimation(TRANSCRIPTION, settings, parameters=chosen)
    hit = svc.generate_estimation(TRANSCRIPTION, settings, parameters=chosen)
    assert len(client.calls) == 1 and hit.cache_status == "hit"
    assert hit.parameters == chosen and hit.prompt_version == "v3"


def test_key_changes_with_the_prompt_version():
    keys = {version: key_for(prompt_version=version) for version in ("v1", "v2", "v3")}
    assert len(set(keys.values())) == 3
