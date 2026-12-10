"""Pydantic models of the HTTP API: the estimation request and response.

Used by `app.routers.estimations`; kept apart from the routing code (as in the course's
`session_2` branch) so the HTTP contract lives in one place.
"""

from datetime import UTC, datetime
from typing import Literal

from pydantic import BaseModel, Field, field_validator

from app.config import LLMProvider
from app.schemas.limits import MAX_DESCRIPTION_CHARS, MIN_DESCRIPTION_CHARS
from app.schemas.parameters import DetailLevel, OutputFormat, ProjectType, PromptParameters
from app.schemas.results import EstimationEvaluation, EstimationResult

EXAMPLE_DESCRIPTION = (
    "En la reunión con el equipo de marketing, el cliente explicó que necesita una landing "
    "page con formulario de contacto, integración con su CRM actual (HubSpot), y una sección "
    "de blog con editor WYSIWYG. El plazo ideal sería tenerlo listo en 4 semanas. El diseño "
    "ya existe en Figma."
)


# --------------------------------------------------------------------------- schemas


class EstimationRequest(BaseModel):
    """A project to estimate: its description and the three prompt parameters (session 4)."""

    description: str = Field(
        min_length=1,
        max_length=MAX_DESCRIPTION_CHARS,
        description=(
            "Project description, usually the transcription (or a summary) of the meeting with "
            f"the client: at least {MIN_DESCRIPTION_CHARS} characters after trimming surrounding "
            "whitespace."
        ),
        examples=[EXAMPLE_DESCRIPTION],
        # The minimum is enforced after trimming (validator below); this only documents it.
        json_schema_extra={"minLength": MIN_DESCRIPTION_CHARS},
    )
    project_type: ProjectType = Field(
        description="Kind of project; the system prompt names it in the estimator's role.",
        examples=["website"],
    )
    detail_level: DetailLevel = Field(
        description=(
            "How deep the estimation goes: summary (breakdown, totals, team and duration only), "
            "medium (every section, short lists) or detailed (assumptions per phase and at "
            "least three risks with mitigations)."
        ),
        examples=["detailed"],
    )
    output_format: OutputFormat = Field(
        description=(
            "Shape of the task breakdown: phases_table (a table of tasks ordered by phase), "
            "line_items (a numbered list) or narrative (prose, one paragraph per phase). The "
            "automatic evaluation applies only to phases_table with medium or detailed detail."
        ),
        examples=["phases_table"],
    )

    use_examples: bool = Field(
        default=True,
        description=(
            "Include the 7 example estimations (CAG context) in the system prompt. With false, "
            "the prompt keeps the rules and format but no examples (not cached)."
        ),
    )
    evaluate: bool = Field(
        default=True,
        description="Run the automatic evaluation; with false, `validation` is null.",
    )
    provider: LLMProvider | None = Field(
        default=None,
        description=(
            "Override LLM_PROVIDER for this request: anthropic, openai or gemini. The provider's "
            "API key must be configured on the server (else 422). Without `model`, the "
            "provider's default model is used: LLM_MODEL for the configured provider, else the "
            "first model of its list (ANTHROPIC_MODELS, OPENAI_MODELS, GEMINI_MODELS) or its "
            "catalog default. GET /api/v1/config lists the providers and their models."
        ),
        examples=["gemini"],
    )
    model: str | None = Field(
        default=None,
        max_length=100,
        description=(
            "Override the model for this request: one of the models the request's provider "
            "(`provider`, else LLM_PROVIDER) offers, i.e. its model list on the server, or all "
            "its catalog models when the list is empty (else 422). GET /api/v1/config lists "
            "them, for example claude-sonnet-5-5, gpt-6.2-sol or gemini-4-hydrogen."
        ),
        examples=["claude-sonnet-5-5"],
    )

    use_cache: bool = Field(
        default=True,
        description=(
            "Use the response cache (when the server has one, REDIS_URL). With false, the LLM "
            "is always called and the fresh result replaces the cached entry."
        ),
    )

    @property
    def parameters(self) -> PromptParameters:
        """The three prompt parameters, as the service and the prompt loader take them."""
        return PromptParameters(self.project_type, self.detail_level, self.output_format)

    @field_validator("model")
    @classmethod
    def _blank_model_is_none(cls, value: str | None) -> str | None:
        value = value.strip() if value else value
        return value or None

    @field_validator("description")
    @classmethod
    def _strip_and_require_text(cls, value: str) -> str:
        value = value.strip()
        if not value:
            raise ValueError("description must not be empty or whitespace only")
        if len(value) < MIN_DESCRIPTION_CHARS:
            raise ValueError(
                f"description must be at least {MIN_DESCRIPTION_CHARS} characters (after trimming)"
            )
        return value


class TokenUsage(BaseModel):
    """Token usage of the LLM call."""

    input_tokens: int = Field(description="Uncached input tokens.")
    output_tokens: int = Field(description="Output tokens, including any reasoning tokens.")
    cache_read_input_tokens: int = Field(description="Input tokens read from the prompt cache.")
    cache_creation_input_tokens: int = Field(
        description="Input tokens written to the prompt cache."
    )


class EstimationValidation(BaseModel):
    """Automatic evaluation of the estimation against the prompt's rules (no LLM call)."""

    is_estimation: bool = Field(
        description="False when the answer is not an estimation (e.g. the text could not be estimated)."
    )
    score: float | None = Field(
        description="Passed checks / applicable checks, from 0 to 1; null when not an estimation.",
        examples=[1.0],
    )
    checks: dict[str, bool | None] = Field(
        description=(
            "Result per check: title, sections, task_table, row_costs, even_hours, subtotal, "
            "contingency, total, vat_note, duration, number_format. True passed, false failed, "
            "null not applicable."
        )
    )
    issues: list[str] = Field(description="One line per failed check, with the figures involved.")

    @classmethod
    def from_evaluation(cls, evaluation: EstimationEvaluation) -> "EstimationValidation":
        return cls(
            is_estimation=evaluation.is_estimation,
            score=evaluation.score,
            checks=dict(evaluation.checks),
            issues=list(evaluation.issues),
        )


CacheStatus = Literal["hit", "miss", "bypass", "disabled", "unavailable"]


class CacheInfo(BaseModel):
    """Response cache outcome. On a hit, this request consumed nothing (`usage` 0, cost 0);
    the `saved_*` fields describe the original call that produced the cached estimation."""

    status: CacheStatus = Field(
        description=(
            "hit: served from the cache; miss: not cached, LLM called and stored; bypass: "
            "use_cache false, LLM called and entry replaced; disabled: no cache configured; "
            "unavailable: the cache did not answer, LLM called."
        ),
        examples=["miss"],
    )
    cached_at: datetime | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Hit only: when the cached estimation was stored (UTC).",
    )
    saved_usage: TokenUsage | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Hit only: token usage of the original call.",
    )
    saved_cost_usd: float | None = Field(
        default=None,
        exclude_if=lambda value: value is None,
        description="Hit only: cost of the original call, which this hit saved.",
    )

    @classmethod
    def from_result(cls, result: EstimationResult) -> "CacheInfo":
        saved = result.cache_saved
        if result.cache_status != "hit" or saved is None:
            return cls(status=result.cache_status)
        return cls(
            status="hit",
            cached_at=datetime.fromisoformat(saved.cached_at),
            saved_usage=TokenUsage(
                input_tokens=saved.input_tokens,
                output_tokens=saved.output_tokens,
                cache_read_input_tokens=saved.cache_read_input_tokens,
                cache_creation_input_tokens=saved.cache_creation_input_tokens,
            ),
            saved_cost_usd=saved.estimated_cost_usd,
        )


FallbackReason = Literal[
    "rate_limited", "server_error", "timeout", "connection", "quota_exhausted", "auth_error"
]


class FailedAttemptResponse(BaseModel):
    """One provider that failed before another answered."""

    provider: str = Field(examples=["anthropic"])
    model: str = Field(examples=["claude-haiku-4-5"])
    reason: FallbackReason = Field(examples=["server_error"])


class FallbackResponse(BaseModel):
    """The estimation came from a fallback provider (LLM_PROVIDERS): what was requested and
    what failed. The response's `provider` and `model` are the ones that answered."""

    requested_provider: str = Field(examples=["anthropic"])
    requested_model: str = Field(examples=["claude-haiku-4-5"])
    reason: FallbackReason = Field(
        description=(
            "Why the requested provider failed: rate_limited (429), server_error (5xx, 529), "
            "timeout, connection, quota_exhausted (no credits), auth_error (401, 403)."
        ),
        examples=["server_error"],
    )
    attempts: list[FailedAttemptResponse] = Field(
        description="Every failed attempt, in order, starting with the requested provider."
    )

    @classmethod
    def from_result(cls, result: EstimationResult) -> "FallbackResponse | None":
        info = result.fallback
        if info is None:
            return None
        return cls(
            requested_provider=info.requested_provider,
            requested_model=info.requested_model,
            reason=info.reason,
            attempts=[
                FailedAttemptResponse(provider=a.provider, model=a.model, reason=a.reason)
                for a in info.attempts
            ],
        )


class EstimationResponse(BaseModel):
    """Generated estimation plus metadata of the LLM call."""

    estimation: str = Field(description="The estimation in Markdown (in Spanish).")
    model: str = Field(
        description="Model that generated the estimation.", examples=["claude-haiku-4-5"]
    )
    provider: str = Field(description="LLM provider.", examples=["anthropic"])
    usage: TokenUsage
    estimated_cost_usd: float | None = Field(
        description="Estimated cost of the call at list prices; null if the model's price is unknown."
    )
    generated_at: datetime = Field(description="When the estimation was generated (UTC).")
    use_examples: bool = Field(description="Whether the system prompt included the examples.")
    prompt_version: str = Field(description="Prompt version used.", examples=["v2"])
    project_type: ProjectType = Field(description="The request's project type.")
    detail_level: DetailLevel = Field(description="The request's detail level.")
    output_format: OutputFormat = Field(description="The request's output format.")
    llm_duration_ms: float | None = Field(
        description="How long the LLM call took, in milliseconds; null on a response cache hit.",
        examples=[8776.0],
    )
    first_token_ms: float | None = Field(
        description=(
            "Time to the first text delta, in milliseconds, for a streamed estimation "
            "(POST /api/v1/estimate/stream); null for POST /api/v1/estimate."
        ),
        examples=[1240.0],
    )
    validation: EstimationValidation | None = Field(
        description=(
            "Automatic structural and arithmetic evaluation of the estimation; null when the "
            "request set evaluate=false, or when its output format and detail level are not the "
            "ones the evaluation checks (only phases_table with medium or detailed)."
        )
    )
    cache: CacheInfo = Field(description="Response cache outcome for this request.")
    fallback: FallbackResponse | None = Field(
        description=(
            "Set when a fallback provider answered (LLM_PROVIDERS); null when the requested "
            "provider answered."
        )
    )

    @classmethod
    def from_result(cls, result: EstimationResult) -> "EstimationResponse":
        """Build the HTTP response from the service result."""
        return cls(
            estimation=result.estimation,
            model=result.model,
            provider=result.provider,
            usage=TokenUsage(
                input_tokens=result.input_tokens,
                output_tokens=result.output_tokens,
                cache_read_input_tokens=result.cache_read_input_tokens,
                cache_creation_input_tokens=result.cache_creation_input_tokens,
            ),
            estimated_cost_usd=result.estimated_cost_usd,
            generated_at=datetime.now(UTC),
            use_examples=result.use_examples,
            prompt_version=result.prompt_version,
            project_type=result.parameters.project_type,
            detail_level=result.parameters.detail_level,
            output_format=result.parameters.output_format,
            llm_duration_ms=result.llm_duration_ms,
            first_token_ms=result.first_token_ms,
            validation=(
                EstimationValidation.from_evaluation(result.evaluation)
                if result.evaluation is not None
                else None
            ),
            cache=CacheInfo.from_result(result),
            fallback=FallbackResponse.from_result(result),
        )


class ErrorResponse(BaseModel):
    """Error body returned by FastAPI's HTTPException."""

    detail: str


# --------------------------------------------------------------------------- stream events


class TokenEvent(BaseModel):
    """Data of a `token` event of `POST /api/v1/estimate/stream`: one text delta."""

    text: str = Field(description="The next piece of the estimation's Markdown.")


class StreamError(BaseModel):
    """Data of an `error` event: a failure after the first token, when the HTTP status is
    already sent. The fields mirror the HTTP error `POST /api/v1/estimate` would return."""

    status_code: int = Field(description="The status code the non-streaming route would use.")
    detail: str = Field(description="What failed; never contains an API key.")
    retryable: bool = Field(description="Whether sending the same request later may succeed.")
    reason: str = Field(
        description=(
            "Upstream failure reason (rate_limited, server_error, timeout, connection, "
            "quota_exhausted, auth_error, rejected), incomplete for an unusable estimation, "
            "or internal for an unexpected error."
        ),
        examples=["server_error"],
    )
