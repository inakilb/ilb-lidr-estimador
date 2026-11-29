"""Application settings loaded from environment variables and the `.env` file.

Process environment variables take precedence over `.env`. Empty values count as
unset, so a fresh copy of `.env.example` falls back to the defaults. Run the app
from the repository root so `.env` is found.
"""

import re
from functools import lru_cache
from typing import Annotated, Literal

from pydantic import SecretStr, ValidationError, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

from app.model_catalog import DEFAULT_MODELS, MODEL_PATTERNS

LLMProvider = Literal["openai", "anthropic"]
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
    )

    openai_api_key: SecretStr | None = None
    anthropic_api_key: SecretStr | None = None
    llm_provider: LLMProvider = "anthropic"
    llm_model: str | None = None
    app_env: str = "development"
    log_level: LogLevel = "DEBUG"
    # Browser origins allowed by CORS, comma-separated in the environment. Empty = CORS off.
    # NoDecode: read the raw string instead of expecting a JSON list.
    cors_allowed_origins: Annotated[list[str], NoDecode] = []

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
            self.llm_model = DEFAULT_MODELS[self.llm_provider]
        return self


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
