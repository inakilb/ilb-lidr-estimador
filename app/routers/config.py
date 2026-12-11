"""Read-only configuration routes, for frontends such as the chat.

`GET /config` lists what a request to the estimation routes may choose (providers with an API
key, their models and fallback lists, whether a response cache is configured); `GET /context`
returns the CAG context (both system prompts for some prompt parameters, and the examples). The app includes this router
with the `/api/v1` prefix. Neither route calls the LLM or Redis, and neither returns an API
key, a key variable name or a Redis connection detail.
"""

from fastapi import APIRouter, Depends

from app.config import Settings
from app.prompts.loader import DEFAULT_PROMPT_VERSION, available_versions, select_examples
from app.routers.estimations import prompt_version_query, settings_dependency
from app.schemas.config import (
    ConfigResponse,
    ContextResponse,
    ExampleEntry,
    FallbackTarget,
    ParameterOptions,
    PromptParameterOptions,
    ProviderOptions,
    SystemPrompts,
)
from app.schemas.parameters import (
    DEFAULT_PROMPT_PARAMETERS,
    DetailLevel,
    OutputFormat,
    ProjectType,
    PromptParameters,
)
from app.services.llm_service import (
    available_providers,
    build_system_prompt,
    default_model,
    fallback_order,
    provider_models,
)

router = APIRouter(tags=["config"])


def _options(enum: type[ProjectType | DetailLevel | OutputFormat], default) -> ParameterOptions:
    return ParameterOptions(values=[member.value for member in enum], default=default.value)


@router.get(
    "/config",
    response_model=ConfigResponse,
    summary="Providers, models and options a request may choose",
    description=(
        "The configured provider and model, the providers a request may use (each with its "
        "default model, its catalog models and its fallback list), whether a response cache "
        "is configured, the default prompt version, and the values of the three required "
        "prompt parameters with the default a form should preselect. No secrets; no LLM or "
        "Redis call."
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
        prompt_version=DEFAULT_PROMPT_VERSION,
        prompt_versions=available_versions(),
        parameters=PromptParameterOptions(
            project_type=_options(ProjectType, DEFAULT_PROMPT_PARAMETERS.project_type),
            detail_level=_options(DetailLevel, DEFAULT_PROMPT_PARAMETERS.detail_level),
            output_format=_options(OutputFormat, DEFAULT_PROMPT_PARAMETERS.output_format),
        ),
    )


@router.get(
    "/context",
    response_model=ContextResponse,
    summary="The CAG context: system prompts and example estimations",
    description=(
        "Both system prompt variants (with and without the examples) for the given prompt "
        "version and parameters, exactly as the LLM receives them, and the example estimations "
        "they inject (in v3, those of the project type). Parameters left out take the defaults "
        "GET /api/v1/config suggests."
    ),
)
def get_context(
    project_type: ProjectType = DEFAULT_PROMPT_PARAMETERS.project_type,
    detail_level: DetailLevel = DEFAULT_PROMPT_PARAMETERS.detail_level,
    output_format: OutputFormat = DEFAULT_PROMPT_PARAMETERS.output_format,
    prompt_version: str = Depends(prompt_version_query),
    settings: Settings = Depends(settings_dependency),
) -> ContextResponse:
    # The settings are not used, but an invalid configuration still answers 500 here as on
    # every other API route.
    parameters = PromptParameters(project_type, detail_level, output_format)
    return ContextResponse(
        prompt_version=prompt_version,
        project_type=project_type,
        detail_level=detail_level,
        output_format=output_format,
        system_prompts=SystemPrompts(
            with_examples=build_system_prompt(True, parameters, prompt_version),
            without_examples=build_system_prompt(False, parameters, prompt_version),
        ),
        examples=[
            ExampleEntry(
                meeting_summary=e.meeting_summary,
                estimation=e.estimation,
                project_type=e.project_type,
            )
            for e in select_examples(prompt_version, project_type)
        ],
    )
