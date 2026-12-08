"""Configuration loading, defaults, validation and secrecy (spec: app-config)."""

import json

import pytest
from pydantic import SecretStr, ValidationError

from app.config import Settings, describe_config_error, get_settings

KEY = "sk-ant-test-SECRET-123"
OTHER = "sk-proj-test-OTHER-456"
GEMINI = "AIza-test-GEMINI-789"


def load(monkeypatch, env=None, dotenv=None):
    """Build settings the way the app does: process env + .env in the working directory."""
    for name, value in (env or {}).items():
        monkeypatch.setenv(name, value)
    if dotenv is not None:
        with open(".env", "w") as f:
            f.write(dotenv)
    return Settings()


def test_values_read_from_dotenv(monkeypatch):
    s = load(monkeypatch, dotenv=f"LLM_PROVIDER=anthropic\nANTHROPIC_API_KEY={KEY}\n")
    assert s.llm_provider == "anthropic"
    assert s.anthropic_api_key.get_secret_value() == KEY


def test_environment_overrides_dotenv(monkeypatch):
    s = load(
        monkeypatch, env={"LOG_LEVEL": "INFO"}, dotenv=f"ANTHROPIC_API_KEY={KEY}\nLOG_LEVEL=DEBUG\n"
    )
    assert s.log_level == "INFO"


def test_defaults_with_only_anthropic_key(monkeypatch):
    s = load(monkeypatch, env={"ANTHROPIC_API_KEY": KEY})
    assert (s.llm_provider, s.llm_model, s.app_env, s.log_level) == (
        "anthropic",
        "claude-haiku-4-5",
        "development",
        "DEBUG",
    )


def test_copy_of_env_example_with_key_uses_defaults(monkeypatch, repo_root):
    template = (repo_root / ".env.example").read_text()
    s = load(monkeypatch, dotenv=template + f"\nANTHROPIC_API_KEY={KEY}\n")
    assert s.llm_provider == "anthropic" and s.llm_model == "claude-haiku-4-5"


def test_model_follows_provider(monkeypatch):
    s = load(monkeypatch, env={"LLM_PROVIDER": "openai", "OPENAI_API_KEY": OTHER})
    assert s.llm_model == "gpt-4o-mini"


def test_explicit_model_wins(monkeypatch):
    s = load(monkeypatch, env={"ANTHROPIC_API_KEY": KEY, "LLM_MODEL": "claude-sonnet-4-5"})
    assert s.llm_model == "claude-sonnet-4-5"


@pytest.mark.parametrize(
    ("env", "mentions"),
    [
        ({"LLM_PROVIDER": "mistral", "ANTHROPIC_API_KEY": KEY}, "llm_provider"),
        ({"LOG_LEVEL": "VERBOSE", "ANTHROPIC_API_KEY": KEY}, "log_level"),
        ({}, "ANTHROPIC_API_KEY"),
        ({"LLM_PROVIDER": "openai"}, "OPENAI_API_KEY"),
        ({"LLM_PROVIDER": "gemini", "ANTHROPIC_API_KEY": KEY}, "GEMINI_API_KEY"),
    ],
    ids=[
        "unknown-provider",
        "invalid-log-level",
        "missing-anthropic-key",
        "missing-openai-key",
        "missing-gemini-key",
    ],
)
def test_invalid_configuration_rejected(monkeypatch, env, mentions):
    with pytest.raises(ValidationError) as exc:
        load(monkeypatch, env=env)
    assert mentions.lower() in str(exc.value).lower()


def test_other_provider_key_not_required(monkeypatch):
    s = load(monkeypatch, env={"ANTHROPIC_API_KEY": KEY})
    assert s.openai_api_key is None


@pytest.mark.parametrize(
    ("provider", "model"),
    [
        ("openai", "claude-haiku-4-5"),
        ("anthropic", "gpt-6-luna"),
        ("anthropic", "o3-mini"),
        ("openai", "gemini-4-carbon"),
        ("gemini", "claude-opus-5-5"),
    ],
)
def test_model_from_other_provider_rejected(monkeypatch, provider, model):
    env = {
        "LLM_PROVIDER": provider,
        "LLM_MODEL": model,
        "ANTHROPIC_API_KEY": KEY,
        "OPENAI_API_KEY": OTHER,
        "GEMINI_API_KEY": GEMINI,
    }
    with pytest.raises(ValidationError) as exc:
        load(monkeypatch, env=env)
    assert "LLM_MODEL" in str(exc.value) and "LLM_PROVIDER" in str(exc.value)


def test_unrecognized_model_name_accepted(monkeypatch):
    s = load(
        monkeypatch,
        env={"LLM_PROVIDER": "openai", "OPENAI_API_KEY": OTHER, "LLM_MODEL": "my-custom-model"},
    )
    assert s.llm_model == "my-custom-model"


def test_secrets_masked(monkeypatch):
    s = load(monkeypatch, env={"ANTHROPIC_API_KEY": KEY, "OPENAI_API_KEY": OTHER})
    dumped = str(s) + repr(s) + json.dumps(s.model_dump(mode="json"))
    assert KEY not in dumped and OTHER not in dumped


def test_describe_config_error_names_variables_not_values():
    with pytest.raises(ValidationError) as exc:
        Settings(_env_file=None, llm_provider="anthropic", openai_api_key=SecretStr(OTHER))
    text = describe_config_error(exc.value)
    assert "ANTHROPIC_API_KEY" in text and OTHER not in text


def test_import_without_configuration(repo_root, tmp_path):
    # Fresh interpreter, empty folder (no .env), no config variables: importing must not fail.
    import os
    import subprocess
    import sys

    env = {
        k: v
        for k, v in os.environ.items()
        if k not in {"ANTHROPIC_API_KEY", "OPENAI_API_KEY", "LLM_PROVIDER", "LLM_MODEL"}
    }
    env["PYTHONPATH"] = str(repo_root)
    result = subprocess.run(
        [sys.executable, "-c", "import app.config, app.main"],
        cwd=tmp_path,
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


def test_get_settings_returns_same_instance(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    assert get_settings() is get_settings()


# --------------------------------------------------------------------------- response cache


def test_cache_off_by_default(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    settings = Settings(_env_file=None)
    assert settings.redis_url is None
    assert settings.redis_username is None and settings.redis_password is None
    assert settings.cache_ttl_seconds == 86400


def test_cache_settings_with_separate_credentials(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("REDIS_URL", " redis://localhost:6379/1 ")
    monkeypatch.setenv("REDIS_USERNAME", "estimador")
    monkeypatch.setenv("REDIS_PASSWORD", "s3cret-redis")
    monkeypatch.setenv("CACHE_TTL_SECONDS", "3600")
    settings = Settings(_env_file=None)
    assert settings.redis_url == "redis://localhost:6379/1"
    assert settings.redis_username == "estimador"
    assert settings.redis_password.get_secret_value() == "s3cret-redis"
    assert settings.cache_ttl_seconds == 3600
    assert "s3cret-redis" not in repr(settings)


def test_password_only_is_valid(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("REDIS_URL", "rediss://cache.example.com:6380")
    monkeypatch.setenv("REDIS_PASSWORD", "s3cret-redis")
    assert Settings(_env_file=None).redis_username is None


def _config_error(monkeypatch, **env) -> ValidationError:
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None)
    return info.value


def test_credentials_in_the_url_rejected_without_echoing_them(monkeypatch):
    error = _config_error(monkeypatch, REDIS_URL="redis://estimador:topsecret@localhost:6379")
    described = describe_config_error(error)
    assert "redis_url" in described
    assert "REDIS_USERNAME" in described and "REDIS_PASSWORD" in described
    assert "topsecret" not in described and "topsecret" not in str(error)


def test_username_without_password_rejected(monkeypatch):
    error = _config_error(
        monkeypatch, REDIS_URL="redis://localhost:6379", REDIS_USERNAME="estimador"
    )
    assert "REDIS_PASSWORD" in describe_config_error(error)


@pytest.mark.parametrize(
    "url", ["http://localhost:6379", "localhost:6379", "redis://", "redis://localhost:99999"]
)
def test_invalid_redis_url_rejected(monkeypatch, url):
    error = _config_error(monkeypatch, REDIS_URL=url)
    assert "redis_url" in describe_config_error(error)
    assert "input_value" not in str(error)  # hide_input_in_errors: the value is never echoed


@pytest.mark.parametrize("ttl", ["0", "-5", "abc"])
def test_invalid_ttl_rejected(monkeypatch, ttl):
    error = _config_error(monkeypatch, CACHE_TTL_SECONDS=ttl)
    assert "cache_ttl_seconds" in describe_config_error(error)


def test_password_never_in_errors(monkeypatch):
    error = _config_error(monkeypatch, REDIS_PASSWORD="s3cret-redis", CACHE_TTL_SECONDS="0")
    assert "s3cret-redis" not in str(error)
    assert "s3cret-redis" not in describe_config_error(error)


# --------------------------------------------------------------------------- provider order


def test_no_provider_order_by_default(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    assert Settings(_env_file=None).llm_providers == []


def test_provider_order_with_spaces(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("OPENAI_API_KEY", OTHER)
    monkeypatch.setenv("LLM_PROVIDERS", " anthropic , openai ")
    assert Settings(_env_file=None).llm_providers == ["anthropic", "openai"]


@pytest.mark.parametrize(
    "providers",
    ["openai", "anthropic,mistral", "anthropic,anthropic"],
    ids=["primary-missing", "unknown", "repeated"],
)
def test_invalid_provider_order(monkeypatch, providers):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("OPENAI_API_KEY", OTHER)
    monkeypatch.setenv("LLM_PROVIDERS", providers)
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None)
    described = describe_config_error(info.value)
    assert "llm_providers" in described or "LLM_PROVIDERS" in described
    assert KEY not in str(info.value) and OTHER not in str(info.value)


def test_listed_provider_needs_its_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("LLM_PROVIDERS", "anthropic,openai")
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None)
    assert "OPENAI_API_KEY" in describe_config_error(info.value)
    assert KEY not in str(info.value)


# --------------------------------------------------------------------------- Gemini


def test_gemini_selected(monkeypatch):
    s = load(monkeypatch, env={"LLM_PROVIDER": "gemini", "GEMINI_API_KEY": GEMINI})
    assert (s.llm_provider, s.llm_model) == ("gemini", "gemini-3.5-flash-lite")
    assert s.gemini_api_key.get_secret_value() == GEMINI and GEMINI not in repr(s)


def test_three_providers_in_order(monkeypatch):
    env = {
        "ANTHROPIC_API_KEY": KEY,
        "OPENAI_API_KEY": OTHER,
        "GEMINI_API_KEY": GEMINI,
        "LLM_PROVIDERS": "anthropic, openai, gemini",
    }
    assert load(monkeypatch, env=env).llm_providers == ["anthropic", "openai", "gemini"]


def test_listed_gemini_needs_its_key(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv("LLM_PROVIDERS", "anthropic,gemini")
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None)
    assert "GEMINI_API_KEY" in describe_config_error(info.value)


# --------------------------------------------------------------------------- model lists


def test_lists_are_empty_by_default(monkeypatch):
    s = load(monkeypatch, env={"ANTHROPIC_API_KEY": KEY})
    assert (s.anthropic_models, s.openai_models, s.gemini_models) == ([], [], [])
    assert s.llm_model == "claude-haiku-4-5"


def test_list_sets_default_and_order(monkeypatch):
    env = {"ANTHROPIC_API_KEY": KEY, "ANTHROPIC_MODELS": " claude-sonnet-5-5, claude-haiku-4-5,"}
    s = load(monkeypatch, env=env)
    assert s.anthropic_models == ["claude-sonnet-5-5", "claude-haiku-4-5"]
    assert s.llm_model == "claude-sonnet-5-5"


def test_list_repeats_dropped(monkeypatch):
    env = {"ANTHROPIC_API_KEY": KEY, "OPENAI_MODELS": "gpt-6-luna,gpt-4o-mini,gpt-6-luna"}
    assert load(monkeypatch, env=env).openai_models == ["gpt-6-luna", "gpt-4o-mini"]


def test_model_follows_the_providers_list(monkeypatch):
    env = {
        "LLM_PROVIDER": "openai",
        "OPENAI_API_KEY": OTHER,
        "OPENAI_MODELS": "gpt-6.2-sol,gpt-4o-mini",
    }
    assert load(monkeypatch, env=env).llm_model == "gpt-6.2-sol"


def test_llm_model_overrides_the_list(monkeypatch):
    env = {
        "ANTHROPIC_API_KEY": KEY,
        "ANTHROPIC_MODELS": "claude-haiku-4-5,claude-opus-5-5",
        "LLM_MODEL": "claude-opus-5-5",
    }
    assert load(monkeypatch, env=env).llm_model == "claude-opus-5-5"


@pytest.mark.parametrize(
    ("variable", "value", "entry"),
    [
        ("OPENAI_MODELS", "gpt-6-luna,claude-haiku-4-5", "claude-haiku-4-5"),
        ("GEMINI_MODELS", "gemini-9-ultra", "gemini-9-ultra"),
        ("ANTHROPIC_MODELS", "claude-sonnet-4-5", "claude-sonnet-4-5"),
    ],
    ids=["foreign", "unknown", "not-in-catalog"],
)
def test_bad_list_entry_named(monkeypatch, variable, value, entry):
    monkeypatch.setenv("ANTHROPIC_API_KEY", KEY)
    monkeypatch.setenv(variable, value)
    with pytest.raises(ValidationError) as info:
        Settings(_env_file=None)
    described = describe_config_error(info.value)
    assert variable.lower() in described and repr(entry) in described
    assert KEY not in described


def test_list_without_the_providers_key_is_allowed(monkeypatch):
    env = {"ANTHROPIC_API_KEY": KEY, "GEMINI_MODELS": "gemini-4-hydrogen"}
    s = load(monkeypatch, env=env)
    assert s.gemini_models == ["gemini-4-hydrogen"] and s.gemini_api_key is None
