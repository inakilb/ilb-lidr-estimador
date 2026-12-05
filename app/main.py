"""FastAPI application: CAG software estimator.

Mounts the estimations router under `/api/v1`, exposes `GET /health`, redirects `/` to
the Swagger UI at `/docs`, and configures structured logging at startup (JSON when
`APP_ENV=production`, console otherwise; see `app.logging_config`). Every request gets a
request ID (`app.middleware`). CORS follows `CORS_ALLOWED_ORIGINS` (`app.cors`, off by default).

Run from the repository root: `uv run uvicorn app.main:app --reload`.
"""

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Literal

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from pydantic import BaseModel, Field, ValidationError

from app.config import Settings, describe_config_error, get_settings
from app.cors import ConfigurableCORSMiddleware
from app.logging_config import configure_logging, get_logger
from app.middleware import RequestIDMiddleware
from app.routers import estimations
from app.services.cache import CacheUnavailable, get_cache
from app.services.llm_service import fallback_order

APP_VERSION = "0.1.0"  # keep in sync with pyproject.toml
API_PREFIX = "/api/v1"

DESCRIPTION = """\
Estimador de proyectos de software con arquitectura **CAG** (Cache-Augmented Generation).

Recibe la transcripción de una reunión con un cliente y devuelve una estimación de software \
generada por un LLM, en español:

1. La transcripción llega a `POST /api/v1/estimate`.
2. Se inyectan en el system prompt unos ejemplos estáticos de estimaciones previas (sin base \
de datos ni retrieval).
3. El LLM genera la estimación: desglose de tareas, totales, supuestos, fuera de alcance, \
riesgos, equipo y duración.

Proveedores: Anthropic (`claude-haiku-4-5` por defecto) y OpenAI (`gpt-4o-mini`), \
seleccionables con `LLM_PROVIDER` y `LLM_MODEL`. `GET /health` muestra el estado del servicio \
y la configuración del LLM, sin llamarlo.
"""

log = get_logger(__name__)


@asynccontextmanager
async def lifespan(_: FastAPI) -> AsyncIterator[None]:
    """Configure logging from the settings at startup; start anyway if they are invalid."""
    try:
        settings = get_settings()
    except ValidationError as e:
        configure_logging("development", "INFO")
        log.error(
            "invalid_configuration",
            problems=describe_config_error(e),
            note="estimations will fail until the configuration is fixed",
        )
    else:
        configure_logging(settings.app_env, settings.log_level)
        log.info(
            "app_started",
            version=APP_VERSION,
            environment=settings.app_env,
            provider=settings.llm_provider,
            model=settings.llm_model,
            log_level=settings.log_level,
        )
    yield
    log.info("app_stopped")


app = FastAPI(
    title="Estimador de software (CAG)",
    description=DESCRIPTION,
    version=APP_VERSION,
    lifespan=lifespan,
)

# Starlette runs the last added middleware first. CORS goes inside the request ID
# middleware, so preflights and CORS-rejected requests also get an ID and are logged.
app.add_middleware(ConfigurableCORSMiddleware)
app.add_middleware(RequestIDMiddleware)

app.include_router(estimations.router, prefix=API_PREFIX)


# --------------------------------------------------------------------------- health


class FallbackTarget(BaseModel):
    """A provider of the fallback list, with the model it uses."""

    provider: str = Field(examples=["openai"])
    model: str = Field(examples=["gpt-4o-mini"])


class LLMInfo(BaseModel):
    """Configured LLM provider and model, and its fallback list (LLM_PROVIDERS)."""

    provider: str = Field(examples=["anthropic"])
    model: str = Field(examples=["claude-haiku-4-5"])
    fallbacks: list[FallbackTarget] = Field(
        default_factory=list,
        description="Providers tried, in order, when the configured one fails; empty = none.",
    )


class HealthResponse(BaseModel):
    """Service status. `degraded` means the process is up but the configuration is invalid."""

    status: Literal["ok", "degraded"]
    version: str
    environment: str | None = Field(
        default=None, description="APP_ENV; null when the configuration is invalid."
    )
    llm: LLMInfo | None = Field(
        default=None, description="Configured LLM; null when the configuration is invalid."
    )
    cache: Literal["ok", "unavailable", "disabled"] | None = Field(
        default=None,
        description=(
            "Response cache: ok (answers a ping), unavailable (configured but not answering; "
            "estimations still work, so status stays ok), disabled (REDIS_URL empty). Absent "
            "when the configuration is invalid."
        ),
    )
    detail: str | None = Field(
        default=None, description="Configuration problem; only present when degraded."
    )


@app.get(
    "/health",
    response_model=HealthResponse,
    response_model_exclude_unset=True,
    tags=["health"],
    summary="Service status (does not call the LLM)",
)
def health() -> HealthResponse:
    """Report whether the service is up and its configuration is usable. Always 200."""
    try:
        settings = get_settings()
    except ValidationError as e:
        return HealthResponse(
            status="degraded",
            version=APP_VERSION,
            environment=None,
            llm=None,
            detail=f"Service misconfigured: {describe_config_error(e)}",
        )
    return HealthResponse(
        status="ok",
        version=APP_VERSION,
        environment=settings.app_env,
        llm=LLMInfo(
            provider=settings.llm_provider,
            model=settings.llm_model,
            fallbacks=[
                FallbackTarget(provider=provider, model=model)
                for provider, model in fallback_order(settings)
            ],
        ),
        cache=_cache_state(settings),
    )


def _cache_state(settings: Settings) -> Literal["ok", "unavailable", "disabled"]:
    """Ping the response cache (short timeouts). Never reported as degraded: the service
    works without it."""
    cache = get_cache(settings)
    if cache is None:
        return "disabled"
    try:
        return "ok" if cache.ping() else "unavailable"
    except CacheUnavailable as e:
        log.warning("cache_unavailable", operation=e.operation, error_type=e.error_type)
        return "unavailable"


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    """Send the base URL to the interactive documentation."""
    return RedirectResponse(url="/docs")
