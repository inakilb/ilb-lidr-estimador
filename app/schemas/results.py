"""Data produced by an estimation: the result, its evaluation, the fallback and cache details.

Plain frozen dataclasses with no behaviour beyond small derived properties. They are built by
`app.services.llm_service` and `app.services.evaluation` and turned into the HTTP response by
`app.schemas.estimation`. They live here, outside the services, so the API contract imports
no service (see the project rule: data classes live in `app/schemas/`).
"""

from dataclasses import dataclass, field

from app.schemas.parameters import DEFAULT_PROMPT_PARAMETERS, PromptParameters


@dataclass(frozen=True)
class EstimationEvaluation:
    """Result of evaluating an estimation's structure and arithmetic."""

    is_estimation: bool
    score: float | None
    checks: dict[str, bool | None] = field(default_factory=dict)
    issues: tuple[str, ...] = ()

    @property
    def failed(self) -> list[str]:
        return [name for name, ok in self.checks.items() if ok is False]


@dataclass(frozen=True)
class FailedAttempt:
    """One attempt that failed with an LLMUpstreamError, before another provider answered."""

    provider: str
    model: str
    reason: str


@dataclass(frozen=True)
class FallbackInfo:
    """Why a result came from a fallback provider: the requested target, the reason it failed
    (`attempts[0].reason`) and every failed attempt, in order."""

    requested_provider: str
    requested_model: str
    reason: str
    attempts: tuple[FailedAttempt, ...]

    @property
    def requested(self) -> str:
        return f"{self.requested_provider}/{self.requested_model}"


@dataclass(frozen=True)
class CachedCall:
    """The call a cache hit saved: its usage, cost and timing, and when it was stored."""

    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int
    cache_creation_input_tokens: int
    estimated_cost_usd: float | None
    llm_duration_ms: float | None
    first_token_ms: float | None
    cached_at: str


@dataclass(frozen=True)
class EstimationResult:
    """A generated estimation plus the metadata of the call that produced it."""

    estimation: str
    model: str
    provider: str
    input_tokens: int
    output_tokens: int
    cache_read_input_tokens: int
    cache_creation_input_tokens: int
    estimated_cost_usd: float | None
    # Whether the system prompt included the CAG examples (request option `use_examples`).
    use_examples: bool = True
    # Automatic evaluation of the estimation text (app.services.evaluation); None when the
    # request skipped it (request option `evaluate`).
    evaluation: EstimationEvaluation | None = None
    # Duration of the provider call (for a stream, until its last event), monotonic clock.
    llm_duration_ms: float | None = None
    # Streamed calls only: time from the start of the call to the first text delta.
    first_token_ms: float | None = None
    # Response cache (app.services.cache): hit, miss, bypass, disabled or unavailable. On a
    # hit, usage and cost are 0, llm_duration_ms is None, and `cache_saved` holds the original
    # call's figures.
    cache_status: str = "disabled"
    cache_saved: CachedCall | None = None
    # When a fallback provider answered (provider-fallback): what was requested and what
    # failed. `provider` and `model` are then the ones that answered.
    fallback: FallbackInfo | None = None
    # Prompt version and parameters the estimation was generated with (session 4). The service
    # always sets both; the defaults only keep results built elsewhere (tests) short.
    prompt_version: str | None = None
    parameters: PromptParameters = DEFAULT_PROMPT_PARAMETERS
