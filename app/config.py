"""Application settings loaded from environment variables and the `.env` file.

Process environment variables take precedence over `.env`. Empty values count as
unset, so a fresh copy of `.env.example` falls back to the defaults. Run the app
from the repository root so `.env` is found.
"""

import re
from functools import lru_cache
from typing import Annotated, Literal
from urllib.parse import urlsplit

from pydantic import PositiveInt, SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.model_catalog import DEFAULT_MODELS, MODEL_PATTERNS, MODELS

LLMProvider = Literal["openai", "anthropic", "gemini"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR", "CRITICAL"]

# An origin is scheme://host[:port]: no path, query or trailing slash, never a wildcard.
_ORIGIN_RE = re.compile(r"https?://[A-Za-z0-9.-]+(:\d{1,5})?")


class Settings(BaseSettings):
    """Typed service configuration. Field names map to upper-case env variables."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        env_ignore_empty=True,
        # Never echo a rejected value in a ValidationError (a Redis URL may carry a password).
        hide_input_in_errors=True,
    )

    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    gemini_api_key: SecretStr | None = None
    llm_provider: LLMProvider = "anthropic"
    llm_model: str | None = None
    app_env: str = "development"
    log_level: LogLevel = "DEBUG"
    # Browser origins allowed by CORS, comma-separated in the environment. Empty = CORS off.
    # NoDecode: read the raw string instead of expecting a JSON list.
    cors_allowed_origins: Annotated[list[str], NoDecode] = []
    # Providers in fallback order, comma-separated (e.g. "anthropic,openai"). Empty = only
    # LLM_PROVIDER, no fallback. Each provider uses its default model.
    llm_providers: Annotated[list[LLMProvider], NoDecode] = []
    # Models offered for each provider, comma-separated, in order; the first is its default.
    # Each must be a catalog model of that provider. Empty = all its catalog models.
    anthropic_models: Annotated[list[str], NoDecode] = []
    openai_models: Annotated[list[str], NoDecode] = []
    gemini_models: Annotated[list[str], NoDecode] = []
    # Response cache (Redis). An empty REDIS_URL turns the cache off. The credentials have their
    # own variables and are never part of the URL.
    redis_url: str | None = None
    redis_username: str | None = None
    redis_password: SecretStr | None = None
    cache_ttl_seconds: PositiveInt = 86400

    @field_validator("llm_providers", mode="before")
    @classmethod
    def _parse_providers(cls, value: object) -> list[str]:
        """Split and trim the comma-separated provider list (names are checked by the type)."""
        if value is None:
            return []
        entries = value.split(",") if isinstance(value, str) else list(value)
        return [str(name).strip() for name in entries if str(name).strip()]

    @field_validator("anthropic_models", "openai_models", "gemini_models", mode="before")
    @classmethod
    def _parse_models(cls, value: object) -> list[str]:
        """Split and trim a comma-separated model list; drop repeats, keep the order."""
        if value is None:
            return []
        entries = value.split(",") if isinstance(value, str) else list(value)
        models: list[str] = []
        for raw in entries:
            name = str(raw).strip()
            if name and name not in models:
                models.append(name)
        return models

    @model_validator(mode="after")
    def _check_model_lists(self) -> "Settings":
        """Every listed model is a catalog model of that list's provider."""
        for provider in sorted(DEFAULT_MODELS):  # every provider with catalog models
            for model in self.models_list(provider):
                info = MODELS.get(model)
                if info is None or info.provider != provider:
                    raise ValueError(
                        f"{provider}_models: {model!r} is not a catalog model of the {provider} provider"
                    )
        return self

    def models_list(self, provider: str) -> list[str]:
        """The model list configured for a provider (`<PROVIDER>_MODELS`); empty if unset."""
        return list(getattr(self, f"{provider}_models", None) or [])

    @field_validator("cors_allowed_origins", mode="before")
    @classmethod
    def _parse_origins(cls, value: object) -> list[str]:
        """Split, trim and validate the origin list; reject wildcards and malformed origins."""
        if value is None:
            return []
        entries = value.split(",") if isinstance(value, str) else list(value)
        origins: list[str] = []
        for raw in entries:
            origin = str(raw).strip()
            if not origin:
                continue
            if "*" in origin:
                raise ValueError(
                    f"CORS_ALLOWED_ORIGINS: wildcard origins are not allowed ({origin!r}); "
                    "list each origin, e.g. https://app.example.com"
                )
            if not _ORIGIN_RE.fullmatch(origin):
                raise ValueError(
                    f"CORS_ALLOWED_ORIGINS: invalid origin {origin!r}; use scheme://host[:port] "
                    "with http or https, without path or trailing slash"
                )
            if origin not in origins:
                origins.append(origin)
        return origins

    @field_validator("redis_url")
    @classmethod
    def _check_redis_url(cls, value: str | None) -> str | None:
        """redis:// or rediss:// with a host; the credentials go in their own variables."""
        if value is None or not value.strip():
            return None
        value = value.strip()
        try:
            parts = urlsplit(value)
            has_credentials = parts.username is not None or parts.password is not None
            valid = parts.scheme in ("redis", "rediss") and bool(parts.hostname)
            parts.port  # noqa: B018 (raises ValueError for an invalid port)
        except ValueError:
            valid, has_credentials = False, False
        if has_credentials:
            raise ValueError(
                "REDIS_URL must not contain credentials; put them in REDIS_USERNAME and "
                "REDIS_PASSWORD"
            )
        if not valid:
            raise ValueError(
                "REDIS_URL must be redis://host[:port][/db] or rediss://host[:port][/db]"
            )
        return value

    @model_validator(mode="after")
    def _check_redis_credentials(self) -> "Settings":
        if self.redis_username and self.redis_password is None:
            raise ValueError("REDIS_PASSWORD is required when REDIS_USERNAME is set")
        return self

    @model_validator(mode="after")
    def _check_provider(self) -> "Settings":
        """Require the selected provider's API key and resolve the default model."""
        key_var = f"{self.llm_provider.upper()}_API_KEY"
        if getattr(self, key_var.lower()) is None:
            raise ValueError(f"{key_var} is required when LLM_PROVIDER={self.llm_provider}")
        if self.llm_model:
            for provider, pattern in MODEL_PATTERNS.items():
                if provider != self.llm_provider and re.match(pattern, self.llm_model):
                    raise ValueError(
                        f"LLM_MODEL={self.llm_model} belongs to the {provider} provider, but LLM_PROVIDER="
                        f"{self.llm_provider}; leave LLM_MODEL empty to use the provider's default model"
                    )
        if not self.llm_model:
            listed = self.models_list(self.llm_provider)
            self.llm_model = listed[0] if listed else DEFAULT_MODELS[self.llm_provider]
        self._check_provider_order()
        return self

    def _check_provider_order(self) -> None:
        """LLM_PROVIDERS: no duplicates, the primary included, every listed provider's key set."""
        if not self.llm_providers:
            return
        if len(set(self.llm_providers)) != len(self.llm_providers):
            raise ValueError("LLM_PROVIDERS must not list a provider twice")
        if self.llm_provider not in self.llm_providers:
            raise ValueError(
                f"LLM_PROVIDERS must include LLM_PROVIDER ({self.llm_provider}), the primary"
            )
        for provider in self.llm_providers:
            key_var = f"{provider.upper()}_API_KEY"
            if getattr(self, key_var.lower()) is None:
                raise ValueError(f"{key_var} is required when LLM_PROVIDERS lists {provider}")


def describe_config_error(error: ValidationError) -> str:
    """Describe an invalid configuration safely: field names and messages, never values."""
    return "; ".join(
        f"{'.'.join(str(part) for part in err['loc']) or 'settings'}: {err['msg']}"
        for err in error.errors()
    )


@lru_cache
def get_settings() -> Settings:
    """Return the shared settings instance, built and validated on first call."""
    return Settings()
