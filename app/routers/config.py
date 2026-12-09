"""Read-only configuration routes, for frontends such as the chat.

`GET /config` lists what a request to the estimation routes may choose (providers with an API
key, their models and fallback lists, whether a response cache is configured); `GET /context`
returns the CAG context (both system prompts and the examples). The app includes this router
with the `/api/v1` prefix. Neither route calls the LLM or Redis, and neither returns an API
key, a key variable name or a Redis connection detail.
"""

from fastapi import APIRouter, Depends

from app.config import Settings
from app.prompts.loader import load_examples
from app.routers.estimations import settings_dependency
from app.schemas.config import (
    ConfigResponse,
    ContextResponse,
    ExampleEntry,
    FallbackTarget,
    ProviderOptions,
    SystemPrompts,
)
from app.services.llm_service import (
    available_providers,
    build_system_prompt,
    default_model,
    fallback_order,
    provider_models,
)

router = APIRouter(tags=["config"])


@router.get(
    "/config",
    response_model=ConfigResponse,
    summary="Providers, models and options a request may choose",
    description=(
        "The configured provider and model, the providers a request may use (each with its "
        "default model, its catalog models and its fallback list) and whether a response cache "
        "is configured. No secrets; no LLM or Redis call."
    ),
)
def get_config(settings: Settings = Depends(settings_dependency)) -> ConfigResponse:
    providers = [
        ProviderOptions(
            name=name,
            default_model=default_model(settings, name),
            models=provider_models(settings, name),
            fallbacks=[
                FallbackTarget(provider=provider, model=model)
                for provider, model in fallback_order(settings, name)
            ],
        )
        for name in available_providers(settings)
    ]
    return ConfigResponse(
        provider=settings.llm_provider,
        model=default_model(settings, settings.llm_provider),
        providers=providers,
        cache_enabled=bool(settings.redis_url),
    )


@router.get(
    "/context",
    response_model=ContextResponse,
    summary="The CAG context: system prompts and example estimations",
    description=(
        "Both system prompt variants (with and without the examples), exactly as the LLM "
        "receives them, and the static example estimations they inject."
    ),
)
def get_context(settings: Settings = Depends(settings_dependency)) -> ContextResponse:
    # The settings are not used, but an invalid configuration still answers 500 here as on
    # every other API route.
    return ContextResponse(
        system_prompts=SystemPrompts(
            with_examples=build_system_prompt(True),
            without_examples=build_system_prompt(False),
        ),
        examples=[
            ExampleEntry(meeting_summary=e.meeting_summary, estimation=e.estimation)
            for e in load_examples()
        ],
    )
