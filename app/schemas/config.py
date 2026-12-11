"""Pydantic models of the read-only configuration API: `GET /api/v1/config` (what a request may
choose) and `GET /api/v1/context` (the CAG context the LLM receives).

Used by `app.routers.config`; `FallbackTarget` is also used by `GET /health`. No model here
carries an API key, a key variable name or a Redis connection detail.
"""

from pydantic import BaseModel, Field

from app.schemas.parameters import DetailLevel, OutputFormat, ProjectType


class FallbackTarget(BaseModel):
    """A provider of the fallback list, with the model it uses."""

    provider: str = Field(examples=["openai"])
    model: str = Field(examples=["gpt-4o-mini"])


class ProviderOptions(BaseModel):
    """A provider a request may use (registered, with an API key configured)."""

    name: str = Field(examples=["anthropic"])
    default_model: str = Field(
        description="Model used when the request sets none.", examples=["claude-haiku-4-5"]
    )
    models: list[str] = Field(
        description="Models a request may choose: the default first, then the provider's other "
        "catalog models in alphabetical order.",
        examples=[["claude-haiku-4-5", "claude-haiku-5-5"]],
    )
    fallbacks: list[FallbackTarget] = Field(
        description="Providers tried, in order, when a request on this provider fails for a "
        "reason another provider may fix; empty without LLM_PROVIDERS."
    )


class ParameterOptions(BaseModel):
    """The values a prompt parameter accepts, in enum order, and the one a form should preselect."""

    values: list[str]
    default: str


class PromptParameterOptions(BaseModel):
    """Options of the three required prompt parameters of an estimation request."""

    project_type: ParameterOptions
    detail_level: ParameterOptions
    output_format: ParameterOptions


class ConfigResponse(BaseModel):
    """What a request to the estimation routes may choose, and the configured defaults."""

    provider: str = Field(description="Configured provider (LLM_PROVIDER).", examples=["anthropic"])
    model: str = Field(
        description="Configured provider's default model (LLM_MODEL or the catalog default).",
        examples=["claude-haiku-4-5"],
    )
    providers: list[ProviderOptions] = Field(
        description="Providers a request may use, the configured one first."
    )
    cache_enabled: bool = Field(
        description="Whether a response cache is configured (REDIS_URL set); Redis is not "
        "contacted, see GET /health for whether it answers."
    )
    prompt_version: str = Field(description="Default prompt version.", examples=["v3"])
    prompt_versions: list[str] = Field(
        description="Every available prompt version, in numeric order; a request may choose one "
        "with the prompt_version query parameter.",
        examples=[["v1", "v2", "v3"]],
    )
    parameters: PromptParameterOptions = Field(
        description="Values of the required prompt parameters, and the default a form should "
        "preselect (the API itself has no default: requests must send them)."
    )


class SystemPrompts(BaseModel):
    """The two system prompt variants, exactly as the LLM receives them."""

    with_examples: str = Field(description="Prompt with the CAG examples (use_examples=true).")
    without_examples: str = Field(description="Prompt without them (use_examples=false).")


class ExampleEntry(BaseModel):
    """A static example estimation injected into the system prompt (CAG)."""

    meeting_summary: str
    estimation: str = Field(description="The example estimation, in Markdown.")
    project_type: ProjectType | None = Field(
        default=None,
        description="The example's project type, in versions that select examples by type (v3).",
    )


class ContextResponse(BaseModel):
    """The CAG context: the system prompts for some prompt parameters, and the examples."""

    prompt_version: str = Field(description="Prompt version of the prompts.", examples=["v3"])
    project_type: ProjectType
    detail_level: DetailLevel
    output_format: OutputFormat
    system_prompts: SystemPrompts = Field(
        description="Both system prompts for these prompt parameters."
    )
    examples: list[ExampleEntry] = Field(
        description="The examples the prompt includes for this version and project type."
    )
