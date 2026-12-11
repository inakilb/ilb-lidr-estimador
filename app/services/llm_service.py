"""LLM service: turns a project description (usually a meeting transcription) into a software
estimation (CAG).

The system prompt carries the estimator role, the estimation rules, the instructions of the
request's prompt parameters (project type, detail level, output format) and the CAG examples.
Its text, the examples included, lives in the versioned Jinja2 templates of `app/prompts/` and
is rendered by `app.prompts.loader` (the default version, `v2`); this module holds no prompt
text. Each variant is identical on every call, so it is sent as one cached block (prompt
caching). The description goes in the single user message. The pattern is:

    [system]    -> instructions for the parameters + example estimations
    [user]      -> the project description
    [assistant] -> the estimation (in Spanish)

Two entry points, with the same arguments, request and result: `generate_estimation()` (one
response, used by the API) and `stream_estimation()` (text deltas, then the result; used by
the Streamlit chat). The result is an `EstimationResult`; it and the other data classes the
service uses are defined in `app.schemas.results` and `app.schemas.providers`, not here.
Every call goes through LiteLLM (`litellm.completion`, behind the `_completion` seam), with
the model named `<provider>/<model>` and the provider's API key passed per call. Providers are
registered in `PROVIDERS` (name -> `ProviderInfo`: LiteLLM prefix and the settings field with
the API key):

- anthropic: `claude-haiku-4-5` by default, `claude-haiku-5-5` supported.
- openai: `gpt-4o-mini` by default (Chat Completions, automatic prompt caching),
  `gpt-6-luna` supported.

Models (provider, prices, extra request options) are described in `app.model_catalog`:
adding a model of an existing provider means adding one entry there.

To add a provider (e.g. Gemini): add it to `LLMProvider` and its API key in `app/config.py`,
add its default model, name pattern and models to `app.model_catalog`, register it in
`PROVIDERS`, and add its request differences (cache markup, token-limit field) to
`_call_kwargs()` if it needs any. Usage, finish reasons and errors come normalised by LiteLLM.

Logged events (structlog, see `app.logging_config`): `llm_request_started` (debug),
`estimation_generated`, `estimation_evaluated`, `estimation_incomplete` (truncated, refused
or empty answers, with their tokens and cost: they are billed too), `estimation_cancelled`
(a stream closed early, with the usage known at that point) and `llm_request_failed`.
Never the API key or the description text.
"""

import hashlib
import os
import time
from collections.abc import Generator, Iterator
from dataclasses import asdict, dataclass, replace
from datetime import UTC, datetime
from functools import lru_cache
from typing import Any

# LiteLLM reads this at import: use its bundled model-price map instead of downloading one
# from GitHub (no network at start-up; prices for the cost come from app.model_catalog anyway).
os.environ.setdefault("LITELLM_LOCAL_MODEL_COST_MAP", "True")
# In its default "DEV" mode LiteLLM loads `.env` into os.environ at import, API keys included.
# The service reads `.env` only through app.config, so that side effect is turned off.
os.environ.setdefault("LITELLM_MODE", "PRODUCTION")

import httpx
import httpx2
import litellm
import openai

from app import model_catalog
from app.config import Settings, get_settings
from app.logging_config import get_logger
from app.prompts.loader import (
    DEFAULT_PROMPT_VERSION,
    check_version,
    render_system_prompt,
    render_user_message,
    select_examples,
    uses_parameters,
)
from app.schemas.parameters import (
    DEFAULT_PROMPT_PARAMETERS,
    DetailLevel,
    OutputFormat,
    PromptParameters,
)
from app.schemas.providers import CallInfo, ProviderInfo
from app.schemas.results import CachedCall, EstimationResult, FailedAttempt, FallbackInfo
from app.services.cache import CacheUnavailable, ResponseCache, cache_key, get_cache, key_prefix
from app.services.evaluation import evaluate_estimation

log = get_logger(__name__)

# LiteLLM: no debug banner, no telemetry, and an unsupported parameter fails loudly instead of
# being dropped silently. No callbacks are registered: LiteLLM logs no request.
litellm.suppress_debug_info = True
litellm.telemetry = False
litellm.drop_params = False

MAX_TOKENS = 16000
REQUEST_TIMEOUT_SECONDS = 60.0
# Transient failures (rate limits, overload, timeouts) are retried by LiteLLM, as the provider
# SDKs did by default.
NUM_RETRIES = 2
# Prefix of the fixed key that routes OpenAI requests sharing a system prompt to the same cache
# (one key per prompt variant, see openai_prompt_cache_key()).
OPENAI_PROMPT_CACHE_KEY_PREFIX = "estimador-cag"

# --------------------------------------------------------------------------- errors


class LLMServiceError(Exception):
    """Base class for every error raised by the LLM service."""


class UnsupportedProviderError(LLMServiceError):
    """The configured provider is not implemented yet."""


class UnsupportedModelError(LLMServiceError):
    """The requested model is not in the catalog or belongs to another provider."""


class ProviderNotConfiguredError(LLMServiceError):
    """The requested provider is implemented, but its API key is not configured."""


class LLMUpstreamError(LLMServiceError):
    """The LLM API or the connection to it failed.

    `retryable`: worth retrying the same provider later. `reason`: what failed, which decides
    whether another provider may answer (`FALLBACK_REASONS`): rate_limited, server_error,
    timeout, connection, quota_exhausted, auth_error, or rejected (never falls back).
    """

    def __init__(
        self,
        message: str,
        *,
        retryable: bool,
        status_code: int | None = None,
        reason: str = "rejected",
    ):
        super().__init__(message)
        self.retryable = retryable
        self.status_code = status_code
        self.reason = reason


# Failures another provider may fix: the request moves to the next provider of its fallback list.
FALLBACK_REASONS = frozenset(
    {"rate_limited", "server_error", "timeout", "connection", "quota_exhausted", "auth_error"}
)


class IncompleteEstimationError(LLMServiceError):
    """The model returned no usable estimation (truncated, refused or empty)."""


# --------------------------------------------------------------------------- cost


def estimate_cost_usd(
    model: str,
    *,
    input_tokens: int,
    output_tokens: int,
    cache_read_input_tokens: int,
    cache_creation_input_tokens: int,
) -> float | None:
    """Estimate the call cost from its token usage at list prices; None if unknown model."""
    prices = model_catalog.prices(model)
    if prices is None:
        return None
    cost = (
        input_tokens * prices.input
        + output_tokens * prices.output
        + cache_creation_input_tokens * prices.cache_write
        + cache_read_input_tokens * prices.cache_read
    ) / 1_000_000
    return round(cost, 6)


def _elapsed_ms(start: float) -> float:
    return round((time.perf_counter() - start) * 1000, 1)


def _parameter_fields(
    parameters: PromptParameters, prompt_version: str, use_examples: bool
) -> dict[str, str | int]:
    """The prompt version, a hash prefix of the system prompt sent, its number of examples and
    the parameters, as log fields: every estimation can be traced to its exact prompt, also
    when the prompt comes from the cache of build_system_prompt()."""
    system = build_system_prompt(use_examples, parameters, prompt_version)
    examples = select_examples(prompt_version, parameters.project_type) if use_examples else []
    return {
        "prompt_version": prompt_version,
        "system_prompt_sha256": hashlib.sha256(system.encode("utf-8")).hexdigest()[:16],
        "example_count": len(examples),
        "project_type": parameters.project_type.value,
        "detail_level": parameters.detail_level.value,
        "output_format": parameters.output_format.value,
    }


# The evaluation checks the seven-section format with the task table: phases_table with every
# section, i.e. medium or detailed detail. Other formats would fail checks for following their
# own instructions.
_EVALUATED_DETAIL_LEVELS = (DetailLevel.MEDIUM, DetailLevel.DETAILED)


def _evaluate(estimation: str, evaluate: bool, parameters: PromptParameters, prompt_version: str):
    """Evaluate when asked and when the format is the one the evaluation checks; log either.
    A version without parameters (v1) always asks for the table format."""
    if not evaluate:
        return None
    if uses_parameters(prompt_version) and (
        parameters.output_format is not OutputFormat.PHASES_TABLE
        or parameters.detail_level not in _EVALUATED_DETAIL_LEVELS
    ):
        log.info(
            "estimation_evaluation_skipped",
            output_format=parameters.output_format.value,
            detail_level=parameters.detail_level.value,
        )
        return None
    evaluation = evaluate_estimation(estimation)
    log.info(
        "estimation_evaluated",
        is_estimation=evaluation.is_estimation,
        score=evaluation.score,
        failed=evaluation.failed,
    )
    return evaluation


def _build_result(
    estimation: str,
    *,
    call: CallInfo,
    input_tokens: int,
    output_tokens: int,
    cache_read_input_tokens: int,
    cache_creation_input_tokens: int,
    use_examples: bool = True,
    parameters: PromptParameters = DEFAULT_PROMPT_PARAMETERS,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    evaluate: bool = True,
    response_cache: str = "disabled",
    fallback_from: str | None = None,
    incomplete: tuple[str, str] | None = None,
) -> EstimationResult:
    """Compute the cost, log the call, check the answer, evaluate it and build the result.

    `incomplete` is `(reason, message)` when the provider reported a truncated or refused
    answer. The cost is computed and logged first, because incomplete answers are billed too;
    then `IncompleteEstimationError(message)` is raised.
    """
    tokens = {
        "input_tokens": input_tokens,
        "output_tokens": output_tokens,
        "cache_read_input_tokens": cache_read_input_tokens,
        "cache_creation_input_tokens": cache_creation_input_tokens,
    }
    cost = estimate_cost_usd(call.model, **tokens)
    fields = {
        **asdict(call),
        "use_examples": use_examples,
        **_parameter_fields(parameters, prompt_version, use_examples),
        **tokens,
        "cost_usd": cost,
    }

    estimation = estimation.strip()
    if incomplete is None and not estimation:
        incomplete = ("empty", "The model returned no text.")
    if incomplete is not None:
        reason, message = incomplete
        log.warning("estimation_incomplete", reason=reason, **fields)
        raise IncompleteEstimationError(message)

    log.info(
        "estimation_generated", response_cache=response_cache, fallback_from=fallback_from, **fields
    )
    evaluation = _evaluate(estimation, evaluate, parameters, prompt_version)
    return EstimationResult(
        estimation=estimation,
        model=call.model,
        provider=call.provider,
        estimated_cost_usd=cost,
        use_examples=use_examples,
        parameters=parameters,
        prompt_version=prompt_version,
        evaluation=evaluation,
        llm_duration_ms=call.llm_duration_ms,
        first_token_ms=call.first_token_ms,
        cache_status=response_cache,
        **tokens,
    )


def _log_request_failed(
    error: "LLMUpstreamError", cause: Exception, *, provider: str, model: str, start: float
) -> None:
    """Log one `llm_request_failed` event for a classified provider failure."""
    headers = getattr(getattr(cause, "response", None), "headers", None) or getattr(
        cause, "litellm_response_headers", None
    )
    retry_after = headers.get("retry-after") if headers else None
    log.warning(
        "llm_request_failed",
        provider=provider,
        model=model,
        error_type=type(error).__name__,
        retryable=error.retryable,
        upstream_status=error.status_code,
        retry_after=retry_after,
        error=str(error),
        llm_duration_ms=_elapsed_ms(start),
    )


# --------------------------------------------------------------------------- prompt


@lru_cache
def build_system_prompt(
    use_examples: bool = True,
    parameters: PromptParameters = DEFAULT_PROMPT_PARAMETERS,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> str:
    """The system prompt for some prompt parameters, with or without the CAG examples,
    rendered from the default prompt version's templates.

    Each variant is deterministic (no timestamps or per-request data) so it can be cached.
    """
    return render_system_prompt(use_examples, parameters, prompt_version)


def build_user_message(
    description: str,
    parameters: PromptParameters = DEFAULT_PROMPT_PARAMETERS,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
) -> str:
    """The user message wrapping the description in tags. Rejects empty input."""
    return render_user_message(description, prompt_version, parameters)


def openai_prompt_cache_key(
    use_examples: bool, parameters: PromptParameters, prompt_version: str = DEFAULT_PROMPT_VERSION
) -> str:
    """OpenAI's `prompt_cache_key` for one system prompt variant: prompt version, parameters
    and whether the examples are included."""
    return "-".join(
        [
            OPENAI_PROMPT_CACHE_KEY_PREFIX,
            prompt_version,
            parameters.project_type.value,
            parameters.detail_level.value,
            parameters.output_format.value,
            "examples" if use_examples else "no-examples",
        ]
    )


# --------------------------------------------------------------------------- providers


# Provider name (LLM_PROVIDER) -> its registration. All go through the same LiteLLM call path.
PROVIDERS: dict[str, ProviderInfo] = {
    "anthropic": ProviderInfo(prefix="anthropic", key_field="anthropic_api_key"),
    "openai": ProviderInfo(prefix="openai", key_field="openai_api_key"),
    "gemini": ProviderInfo(prefix="gemini", key_field="gemini_api_key"),
}


def _completion(**kwargs: Any) -> Any:
    """The only place that calls LiteLLM (tests replace it)."""
    return litellm.completion(**kwargs)


def _call_kwargs(
    settings: Settings,
    description: str,
    use_examples: bool,
    parameters: PromptParameters,
    prompt_version: str,
    *,
    stream: bool,
) -> dict[str, Any]:
    """The LiteLLM call for one request, shared by both modes (streaming adds only its flags).

    The per-provider differences are data: Anthropic gets the system prompt as one block marked
    for prompt caching and `max_tokens`; OpenAI caches prompts of 1,024+ tokens automatically
    and gets a fixed `prompt_cache_key` per prompt variant and `max_completion_tokens`; Gemini
    caches repeated prefixes implicitly, so it gets a plain system message (sent by LiteLLM as
    the system instruction) and `max_completion_tokens`, with no cache parameter (LiteLLM would
    reject `prompt_cache_key` for it). The catalog's per-model options (Claude
    `output_config`, `reasoning_effort`, which LiteLLM sends to Gemini as `thinkingLevel`)
    are passed as they are.
    """
    provider = settings.llm_provider
    model = settings.llm_model
    info = PROVIDERS[provider]
    system_prompt = build_system_prompt(use_examples, parameters, prompt_version)
    kwargs: dict[str, Any] = {
        "model": f"{info.prefix}/{model}",
        "api_key": getattr(settings, info.key_field).get_secret_value(),  # validated earlier
        "timeout": REQUEST_TIMEOUT_SECONDS,
        "num_retries": NUM_RETRIES,
    }
    if provider == "anthropic":
        system: Any = [
            {"type": "text", "text": system_prompt, "cache_control": {"type": "ephemeral"}}
        ]
        kwargs["max_tokens"] = MAX_TOKENS
    elif provider == "gemini":
        system = system_prompt
        kwargs["max_completion_tokens"] = MAX_TOKENS
    else:
        system = system_prompt
        kwargs["max_completion_tokens"] = MAX_TOKENS
        kwargs["prompt_cache_key"] = openai_prompt_cache_key(
            use_examples, parameters, prompt_version
        )
    kwargs["messages"] = [
        {"role": "system", "content": system},
        {"role": "user", "content": build_user_message(description, parameters, prompt_version)},
    ]
    kwargs.update(model_catalog.request_options(model))
    if stream:
        kwargs["stream"] = True
        kwargs["stream_options"] = {"include_usage": True}
    return kwargs


# --------------------------------------------------------------------------- responses

Usage = dict[str, int]  # input, output, cache read and cache write tokens (_build_result kwargs)
Incomplete = tuple[str, str] | None  # (reason, message) for _build_result, or None

REFUSAL_FINISH_REASONS = {"content_filter", "refusal"}


def _normalised_usage(usage: Any) -> Usage:
    """The service's four token fields from a LiteLLM usage object.

    LiteLLM's `prompt_tokens` includes the cache-read and cache-write tokens (for Anthropic and
    OpenAI alike), so only the rest is reported as `input_tokens`.
    """
    details = getattr(usage, "prompt_tokens_details", None)
    cache_read = getattr(usage, "cache_read_input_tokens", None) or (
        getattr(details, "cached_tokens", None) if details is not None else None
    )
    cache_write = getattr(usage, "cache_creation_input_tokens", None) or (
        getattr(details, "cache_write_tokens", None) if details is not None else None
    )
    cache_read, cache_write = cache_read or 0, cache_write or 0
    return {
        "input_tokens": max((usage.prompt_tokens or 0) - cache_read - cache_write, 0),
        "output_tokens": usage.completion_tokens or 0,
        "cache_read_input_tokens": cache_read,
        "cache_creation_input_tokens": cache_write,
    }


def _incomplete(finish_reason: str | None, refusal: str | None) -> Incomplete:
    """Truncated or refused answers (an empty one is caught by `_build_result`)."""
    if finish_reason == "length":
        return ("truncated", "The estimation was truncated (token limit reached).")
    if finish_reason in REFUSAL_FINISH_REASONS or refusal:
        return ("refused", "The model declined the request.")
    return None


def _request_id(response: Any) -> str | None:
    """The provider's request ID from LiteLLM's response headers, else the response ID."""
    hidden = getattr(response, "_hidden_params", None) or {}
    headers = hidden.get("additional_headers") or {}
    return headers.get("llm_provider-request-id") or getattr(response, "id", None)


# --------------------------------------------------------------------------- errors (LiteLLM)


def _is_quota_exhausted(e: Exception) -> bool:
    """True when the provider account has no credits (not a temporary rate limit).

    OpenAI: error code `insufficient_quota`. Anthropic: a message that mentions the credit
    balance. LiteLLM's message embeds the provider's error body, so both are found in it.
    """
    code = getattr(e, "code", None)
    message = str(getattr(e, "message", "") or e).lower()
    return (
        code == "insufficient_quota"
        or "insufficient_quota" in message
        or ("credit balance" in message)
    )


def _upstream_error(e: Exception) -> LLMUpstreamError:
    """Map a LiteLLM exception to LLMUpstreamError, most specific first. Never includes the key."""
    if isinstance(e, litellm.Timeout):
        return LLMUpstreamError("The LLM API timed out.", retryable=True, reason="timeout")
    if isinstance(e, (httpx.TransportError, httpx2.TransportError)):
        # A stream cut partway, below LiteLLM's exception mapping.
        return LLMUpstreamError(
            "The connection to the LLM API was lost.", retryable=True, reason="connection"
        )
    status = getattr(e, "status_code", None)
    if isinstance(e, litellm.APIConnectionError) and not (
        status and status >= 400 and status != 500
    ):
        return LLMUpstreamError(
            "Could not connect to the LLM API.", retryable=True, reason="connection"
        )
    if isinstance(status, int):
        detail = f"LLM API error {status}"
        if _is_quota_exhausted(e):
            return LLMUpstreamError(
                f"{detail}: the LLM provider account has no credits (quota exhausted).",
                retryable=False,
                status_code=status,
                reason="quota_exhausted",
            )
        if isinstance(e, litellm.RateLimitError) or status == 429:
            return LLMUpstreamError(
                f"{detail}: rate limited.",
                retryable=True,
                status_code=status,
                reason="rate_limited",
            )
        if status >= 500:
            return LLMUpstreamError(
                f"{detail}: server error or overloaded.",
                retryable=True,
                status_code=status,
                reason="server_error",
            )
        if isinstance(e, litellm.AuthenticationError) or status == 401:
            return LLMUpstreamError(
                f"{detail}: invalid API key.",
                retryable=False,
                status_code=status,
                reason="auth_error",
            )
        if isinstance(e, litellm.PermissionDeniedError) or status == 403:
            return LLMUpstreamError(
                f"{detail}: permission denied.",
                retryable=False,
                status_code=status,
                reason="auth_error",
            )
        if isinstance(e, litellm.NotFoundError) or status == 404:
            return LLMUpstreamError(
                f"{detail}: model not found.", retryable=False, status_code=status
            )
        return LLMUpstreamError(f"{detail}: request rejected.", retryable=False, status_code=status)
    return LLMUpstreamError("Unexpected LLM API error.", retryable=False)


# Exceptions a LiteLLM call can raise for provider or connection problems.
UPSTREAM_EXCEPTIONS = (openai.OpenAIError, httpx.TransportError, httpx2.TransportError)


# --------------------------------------------------------------------------- shared call helpers


def _log_request_started(
    provider: str,
    model: str,
    use_examples: bool,
    parameters: PromptParameters,
    prompt_version: str,
    description_chars: int,
    streamed: bool,
) -> None:
    log.debug(
        "llm_request_started",
        provider=provider,
        model=model,
        use_examples=use_examples,
        **_parameter_fields(parameters, prompt_version, use_examples),
        streamed=streamed,
        description_chars=description_chars,
    )


def _upstream_failure(e: Exception, *, provider: str, model: str, start: float) -> LLMUpstreamError:
    """Classify and log a provider failure; return the error to raise (`from e`)."""
    error = _upstream_error(e)
    _log_request_failed(error, e, provider=provider, model=model, start=start)
    return error


@dataclass
class _StreamProgress:
    """What a stream has delivered so far: timing, text size and provider identifiers."""

    start: float
    first_token_ms: float | None = None
    output_chars: int = 0
    model_snapshot: str | None = None
    provider_request_id: str | None = None

    def received(self, text: str) -> None:
        if self.first_token_ms is None:
            self.first_token_ms = _elapsed_ms(self.start)
        self.output_chars += len(text)


def _log_cancelled(
    progress: _StreamProgress,
    *,
    provider: str,
    model: str,
    use_examples: bool,
    parameters: PromptParameters,
    prompt_version: str,
    description_chars: int,
) -> None:
    """Log a stream closed by its consumer, with what is known at that point.

    LiteLLM reports usage only at the end of a stream, so every token field is null: never
    estimated. The exact cost of the call can be found with `provider_request_id`.
    """
    log.warning(
        "estimation_cancelled",
        provider=provider,
        model=model,
        model_snapshot=progress.model_snapshot,
        provider_request_id=progress.provider_request_id,
        use_examples=use_examples,
        **_parameter_fields(parameters, prompt_version, use_examples),
        description_chars=description_chars,
        output_chars=progress.output_chars,
        first_token_ms=progress.first_token_ms,
        llm_duration_ms=_elapsed_ms(progress.start),
        input_tokens=None,
        cache_read_input_tokens=None,
        cache_creation_input_tokens=None,
        output_tokens=None,
        cost_usd_known=None,
    )


# --------------------------------------------------------------------------- calls


def _generate(
    description: str,
    settings: Settings,
    *,
    use_examples: bool = True,
    parameters: PromptParameters = DEFAULT_PROMPT_PARAMETERS,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    evaluate: bool = True,
    response_cache: str = "disabled",
    fallback_from: str | None = None,
) -> EstimationResult:
    """One LiteLLM call, one response: the estimation and its metadata."""
    provider, model = settings.llm_provider, settings.llm_model
    kwargs = _call_kwargs(
        settings, description, use_examples, parameters, prompt_version, stream=False
    )
    description_chars = len(description.strip())
    _log_request_started(
        provider, model, use_examples, parameters, prompt_version, description_chars, streamed=False
    )

    start = time.perf_counter()
    try:
        response = _completion(**kwargs)
    except UPSTREAM_EXCEPTIONS as e:
        raise _upstream_failure(e, provider=provider, model=model, start=start) from e
    choice = response.choices[0]
    message = choice.message
    call = CallInfo(
        provider=provider,
        model=model,
        model_snapshot=getattr(response, "model", None),
        provider_request_id=_request_id(response),
        stop_reason=choice.finish_reason,
        description_chars=description_chars,
        llm_duration_ms=_elapsed_ms(start),
    )
    return _build_result(
        message.content or "",
        call=call,
        incomplete=_incomplete(choice.finish_reason, getattr(message, "refusal", None)),
        use_examples=use_examples,
        parameters=parameters,
        prompt_version=prompt_version,
        evaluate=evaluate,
        response_cache=response_cache,
        fallback_from=fallback_from,
        **_normalised_usage(response.usage),
    )


def _stream(
    description: str,
    settings: Settings,
    *,
    use_examples: bool = True,
    parameters: PromptParameters = DEFAULT_PROMPT_PARAMETERS,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    evaluate: bool = True,
    response_cache: str = "disabled",
    fallback_from: str | None = None,
) -> Generator[str, None, EstimationResult]:
    """One streamed LiteLLM call: yield text deltas, return the result built from the finish
    reason and the final usage chunk."""
    provider, model = settings.llm_provider, settings.llm_model
    kwargs = _call_kwargs(
        settings, description, use_examples, parameters, prompt_version, stream=True
    )
    description_chars = len(description.strip())
    _log_request_started(
        provider, model, use_examples, parameters, prompt_version, description_chars, streamed=True
    )

    progress = _StreamProgress(start=time.perf_counter())
    try:
        stream = _completion(**kwargs)
    except UPSTREAM_EXCEPTIONS as e:
        raise _upstream_failure(e, provider=provider, model=model, start=progress.start) from e
    progress.provider_request_id = (
        _request_id(stream) if hasattr(stream, "_hidden_params") else None
    )

    parts: list[str] = []
    refusal: list[str] = []
    finish_reason = None
    usage = None
    try:
        for chunk in stream:
            progress.model_snapshot = progress.model_snapshot or getattr(chunk, "model", None)
            if getattr(chunk, "usage", None) is not None:
                usage = chunk.usage
            for choice in chunk.choices or []:
                delta = choice.delta
                if delta is not None and getattr(delta, "refusal", None):
                    refusal.append(delta.refusal)  # never yielded as estimation text
                if delta is not None and delta.content:
                    progress.received(delta.content)
                    parts.append(delta.content)
                    yield delta.content
                if choice.finish_reason:
                    finish_reason = choice.finish_reason
    except GeneratorExit:
        _log_cancelled(
            progress,
            provider=provider,
            model=model,
            use_examples=use_examples,
            parameters=parameters,
            prompt_version=prompt_version,
            description_chars=description_chars,
        )
        raise
    except UPSTREAM_EXCEPTIONS as e:
        raise _upstream_failure(e, provider=provider, model=model, start=progress.start) from e
    finally:
        stream.close()

    if usage is None:
        error = LLMUpstreamError(
            "The stream ended without usage.", retryable=True, reason="server_error"
        )
        _log_request_failed(error, error, provider=provider, model=model, start=progress.start)
        raise error
    progress.provider_request_id = _request_id(stream) or progress.provider_request_id
    call = CallInfo(
        provider=provider,
        model=model,
        model_snapshot=progress.model_snapshot,
        provider_request_id=progress.provider_request_id,
        stop_reason=finish_reason,
        description_chars=description_chars,
        llm_duration_ms=_elapsed_ms(progress.start),
        streamed=True,
        first_token_ms=progress.first_token_ms,
    )
    return _build_result(
        "".join(parts),
        call=call,
        incomplete=_incomplete(finish_reason, "".join(refusal)),
        use_examples=use_examples,
        parameters=parameters,
        prompt_version=prompt_version,
        evaluate=evaluate,
        response_cache=response_cache,
        fallback_from=fallback_from,
        **_normalised_usage(usage),
    )


# --------------------------------------------------------------------------- streaming wrapper


class EstimationStream:
    """A streamed estimation: iterate it for the text deltas, then read `result`.

    `result` is None until the iteration ends normally; it then holds the same
    `EstimationResult` a non-streaming call would return. Errors (`LLMUpstreamError`,
    `IncompleteEstimationError`) are raised from the iteration. `close()` stops the stream
    early: the provider stream is closed and `estimation_cancelled` is logged; on a stream
    that has finished, or never started, it does nothing.
    """

    def __init__(self, deltas: Generator[str, None, EstimationResult]):
        self._deltas = deltas
        self.result: EstimationResult | None = None

    def __iter__(self) -> Iterator[str]:
        return self

    def __next__(self) -> str:
        try:
            return next(self._deltas)
        except StopIteration as stop:
            self.result = stop.value
            raise

    def close(self) -> None:
        self._deltas.close()


# --------------------------------------------------------------------------- entry points


def _api_key_var(provider: str) -> str:
    return f"{provider.upper()}_API_KEY"


def _has_api_key(settings: Settings, provider: str) -> bool:
    info = PROVIDERS.get(provider)
    return info is not None and getattr(settings, info.key_field, None) is not None


def available_providers(settings: Settings) -> list[str]:
    """The registered providers whose API key is configured, the configured provider first."""
    names = [settings.llm_provider, *(p for p in PROVIDERS if p != settings.llm_provider)]
    return [p for p in names if p in PROVIDERS and _has_api_key(settings, p)]


def models_for(settings: Settings, provider: str) -> list[str]:
    """The models `provider` offers, in order: its model list (`<PROVIDER>_MODELS`), or all of
    its catalog models in catalog order (cheap to frontier, the catalog default first)."""
    listed = settings.models_list(provider)
    if listed:
        return listed
    default = model_catalog.DEFAULT_MODELS.get(provider)
    catalog = [name for name, info in model_catalog.MODELS.items() if info.provider == provider]
    return [default, *(m for m in catalog if m != default)] if default in catalog else catalog


def default_model(settings: Settings, provider: str) -> str:
    """The model used for `provider` when the request sets none: LLM_MODEL for the configured
    provider, else the first model it offers (its list's first entry or catalog default)."""
    if provider == settings.llm_provider and settings.llm_model:
        return settings.llm_model
    offered = models_for(settings, provider)
    return offered[0] if offered else model_catalog.DEFAULT_MODELS[provider]


def provider_models(settings: Settings, provider: str) -> list[str]:
    """The models a request on `provider` may choose (also for display): its default model
    first (LLM_MODEL for the configured provider, even if it is not in the catalog), then the
    rest of the models it offers, in order (`models_for()`)."""
    first = default_model(settings, provider)
    return [first, *(name for name in models_for(settings, provider) if name != first)]


def _resolve_settings(settings: Settings, provider_name: str, model: str | None) -> Settings:
    """The settings for one request: the effective provider (its key must be configured) and
    model (a catalog model of that provider when given, else the provider's default)."""
    if not _has_api_key(settings, provider_name):
        available = available_providers(settings)
        raise ProviderNotConfiguredError(
            f"Provider '{provider_name}' is not available: {_api_key_var(provider_name)} is not "
            f"set; available providers: {', '.join(available) or 'none'}."
        )
    if model:
        allowed = provider_models(settings, provider_name)
        if model not in allowed:
            info = model_catalog.MODELS.get(model)
            if info is None:
                reason = "is not in the model catalog"
            elif info.provider != provider_name:
                reason = f"belongs to the {info.provider} provider"
            else:
                reason = f"is not in {provider_name.upper()}_MODELS"
            raise UnsupportedModelError(
                f"Model '{model}' {reason}; for the {provider_name} provider the allowed "
                f"models are: {', '.join(allowed)}."
            )
    if provider_name == settings.llm_provider and not model:
        return settings
    return settings.model_copy(
        update={
            "llm_provider": provider_name,
            "llm_model": model or default_model(settings, provider_name),
        }
    )


def _prepare(
    description: str,
    settings: Settings | None,
    provider: str | None,
    model: str | None,
    parameters: PromptParameters,
    prompt_version: str,
) -> Settings:
    """Checks shared by both entry points, done before any request: the settings for this
    request (effective provider and model). The description is checked with the request's own
    prompt version, so the render log never names another one."""
    settings = settings or get_settings()
    build_user_message(description, parameters, prompt_version)  # before choosing a provider
    name = provider or settings.llm_provider
    if name not in PROVIDERS:
        raise UnsupportedProviderError(
            f"LLM provider '{name}' is not implemented; available: {', '.join(PROVIDERS)}."
        )
    return _resolve_settings(settings, name, model)


# --------------------------------------------------------------------------- response cache

# Fields every stored entry must have (an entry missing one is ignored, as a miss).
_ENTRY_FIELDS = (
    "estimation",
    "provider",
    "model",
    "use_examples",
    "input_tokens",
    "output_tokens",
    "cache_read_input_tokens",
    "cache_creation_input_tokens",
    "estimated_cost_usd",
    "llm_duration_ms",
    "first_token_ms",
    "cached_at",
)


@dataclass(frozen=True)
class _CachePlan:
    """What the cache decided for one request, before any LLM call."""

    status: str  # hit, miss, bypass, disabled or unavailable
    cache: ResponseCache | None = None  # where to store the result (None: do not store)
    key: str | None = None
    entry: dict[str, Any] | None = None  # the stored entry, on a hit


def _request_cache_key(
    description: str,
    settings: Settings,
    use_examples: bool,
    parameters: PromptParameters,
    prompt_version: str,
) -> str:
    """The key of everything that shapes the request sent to the LLM (never `evaluate`). The
    prompt version and parameters are in it through the system prompt text."""
    return cache_key(
        system=build_system_prompt(use_examples, parameters, prompt_version),
        user=build_user_message(description, parameters, prompt_version),
        provider=settings.llm_provider,
        model=settings.llm_model,
        request_options=model_catalog.request_options(settings.llm_model),
        max_tokens=MAX_TOKENS,
    )


def _log_cache_unavailable(error: CacheUnavailable) -> None:
    log.warning("cache_unavailable", operation=error.operation, error_type=error.error_type)


def _plan_cache(
    description: str,
    settings: Settings,
    use_examples: bool,
    parameters: PromptParameters,
    prompt_version: str,
    use_cache: bool,
) -> _CachePlan:
    """Look the request up (unless bypassed). A failed lookup is not retried for storing, so a
    down cache costs one timeout per request at most."""
    cache = get_cache(settings)
    if cache is None:
        return _CachePlan("disabled")
    key = _request_cache_key(description, settings, use_examples, parameters, prompt_version)
    if not use_cache:
        return _CachePlan("bypass", cache, key)
    try:
        entry = cache.get(key)
    except CacheUnavailable as e:
        _log_cache_unavailable(e)
        return _CachePlan("unavailable", key=key)
    if entry is None or not all(field in entry for field in _ENTRY_FIELDS):
        log.debug("cache_miss", key_prefix=key_prefix(key))
        return _CachePlan("miss", cache, key)
    return _CachePlan("hit", cache, key, entry)


def _hit_result(
    plan: _CachePlan,
    *,
    evaluate: bool,
    parameters: PromptParameters,
    prompt_version: str,
    streamed: bool,
    first_token_ms: float | None = None,
) -> EstimationResult:
    """The result of a cache hit: nothing consumed by this request, the saved call recorded,
    and the stored text evaluated again (under the current rules) when asked."""
    entry = plan.entry
    assert entry is not None and plan.key is not None
    saved = CachedCall(**{field: entry[field] for field in _ENTRY_FIELDS[4:]})
    log.info(
        "cache_hit",
        key_prefix=key_prefix(plan.key),
        provider=entry["provider"],
        model=entry["model"],
        cached_at=entry["cached_at"],
        saved_cost_usd=entry["estimated_cost_usd"],
        streamed=streamed,
    )
    evaluation = _evaluate(entry["estimation"], evaluate, parameters, prompt_version)
    return EstimationResult(
        estimation=entry["estimation"],
        model=entry["model"],
        provider=entry["provider"],
        input_tokens=0,
        output_tokens=0,
        cache_read_input_tokens=0,
        cache_creation_input_tokens=0,
        estimated_cost_usd=0.0,
        use_examples=entry["use_examples"],
        evaluation=evaluation,
        llm_duration_ms=None,
        first_token_ms=first_token_ms,
        cache_status="hit",
        cache_saved=saved,
        # The key holds the prompt version and parameters, so they are the request's.
        prompt_version=prompt_version,
        parameters=parameters,
    )


def _store(plan: _CachePlan, result: EstimationResult, settings: Settings) -> EstimationResult:
    """Store a fresh result (miss or bypass, which replaces the entry). Never the
    description or the evaluation. A failed write turns the status into `unavailable`."""
    if plan.cache is None or plan.key is None or plan.status not in ("miss", "bypass"):
        return result
    entry = {
        "estimation": result.estimation,
        "provider": result.provider,
        "model": result.model,
        "use_examples": result.use_examples,
        "input_tokens": result.input_tokens,
        "output_tokens": result.output_tokens,
        "cache_read_input_tokens": result.cache_read_input_tokens,
        "cache_creation_input_tokens": result.cache_creation_input_tokens,
        "estimated_cost_usd": result.estimated_cost_usd,
        "llm_duration_ms": result.llm_duration_ms,
        "first_token_ms": result.first_token_ms,
        "cached_at": datetime.now(UTC).isoformat(timespec="seconds"),
    }
    try:
        plan.cache.set(plan.key, entry, settings.cache_ttl_seconds)
    except CacheUnavailable as e:
        _log_cache_unavailable(e)
        return replace(result, cache_status="unavailable")
    log.debug(
        "cache_stored",
        key_prefix=key_prefix(plan.key),
        ttl_seconds=settings.cache_ttl_seconds,
        bypass=plan.status == "bypass",
    )
    return result


def _replay_hit(
    plan: _CachePlan,
    evaluate: bool,
    parameters: PromptParameters,
    prompt_version: str,
    start: float,
) -> Generator[str, None, EstimationResult]:
    """A streamed hit: the stored text as one delta, then the hit result."""
    assert plan.entry is not None
    first_token_ms = _elapsed_ms(start)
    yield plan.entry["estimation"]
    return _hit_result(
        plan,
        evaluate=evaluate,
        parameters=parameters,
        prompt_version=prompt_version,
        streamed=True,
        first_token_ms=first_token_ms,
    )


def _stream_and_store(
    deltas: Generator[str, None, EstimationResult], plan: _CachePlan, settings: Settings
) -> Generator[str, None, EstimationResult]:
    """Stream a miss or bypass, and store it only once the stream has ended normally: a
    closed (cancelled) or failed stream never reaches the store."""
    result = yield from deltas
    return _store(plan, result, settings)


# --------------------------------------------------------------------------- fallback


def _fallback_targets(configured: Settings, requested: Settings) -> list[Settings]:
    """The request's fallback attempts, in order: LLM_PROVIDERS without the request's provider,
    each with its default model. Empty when LLM_PROVIDERS sets no fallback."""
    return [
        requested.model_copy(
            update={"llm_provider": name, "llm_model": default_model(configured, name)}
        )
        for name in configured.llm_providers
        if name != requested.llm_provider
    ]


def fallback_order(settings: Settings, provider: str | None = None) -> list[tuple[str, str]]:
    """(provider, model) of the fallback list for a request on `provider` (default: the
    configured one), for display (chat options, /health)."""
    requested = settings.model_copy(update={"llm_provider": provider or settings.llm_provider})
    return [(t.llm_provider, t.llm_model) for t in _fallback_targets(settings, requested)]


def _fallback_info(requested: Settings, failed: list[FailedAttempt]) -> FallbackInfo | None:
    if not failed:
        return None
    return FallbackInfo(
        requested_provider=requested.llm_provider,
        requested_model=requested.llm_model,
        reason=failed[0].reason,
        attempts=tuple(failed),
    )


def _log_fallback(
    failed: Settings, next_target: Settings, error: LLMUpstreamError, *, streamed: bool
) -> None:
    log.warning(
        "llm_fallback",
        from_provider=failed.llm_provider,
        from_model=failed.llm_model,
        to_provider=next_target.llm_provider,
        to_model=next_target.llm_model,
        reason=error.reason,
        upstream_status=error.status_code,
        streamed=streamed,
    )


def _with_fallback(result: EstimationResult, fallback: FallbackInfo | None) -> EstimationResult:
    return replace(result, fallback=fallback) if fallback is not None else result


def _attempt(
    description: str,
    settings: Settings,
    *,
    use_examples: bool,
    parameters: PromptParameters,
    prompt_version: str,
    evaluate: bool,
    use_cache: bool,
    fallback: FallbackInfo | None,
) -> EstimationResult:
    """One target: cache lookup, then a hit or a call, then the store (under this target's
    key, so a fallback answer never fills the requested target's key)."""
    plan = _plan_cache(description, settings, use_examples, parameters, prompt_version, use_cache)
    if plan.status == "hit":
        hit = _hit_result(
            plan,
            evaluate=evaluate,
            parameters=parameters,
            prompt_version=prompt_version,
            streamed=False,
        )
        return _with_fallback(hit, fallback)
    result = _generate(
        description,
        settings,
        use_examples=use_examples,
        parameters=parameters,
        prompt_version=prompt_version,
        evaluate=evaluate,
        response_cache=plan.status,
        fallback_from=fallback.requested if fallback else None,
    )
    return _with_fallback(_store(plan, result, settings), fallback)


def _attempt_stream(
    description: str,
    settings: Settings,
    *,
    use_examples: bool,
    parameters: PromptParameters,
    prompt_version: str,
    evaluate: bool,
    use_cache: bool,
    fallback: FallbackInfo | None,
) -> Generator[str, None, EstimationResult]:
    """One streamed target. The cache is looked up now (eagerly), the call starts on the
    first `next()`."""
    start = time.perf_counter()
    plan = _plan_cache(description, settings, use_examples, parameters, prompt_version, use_cache)
    if plan.status == "hit":
        deltas = _replay_hit(plan, evaluate, parameters, prompt_version, start)
    else:
        deltas = _stream_and_store(
            _stream(
                description,
                settings,
                use_examples=use_examples,
                parameters=parameters,
                prompt_version=prompt_version,
                evaluate=evaluate,
                response_cache=plan.status,
                fallback_from=fallback.requested if fallback else None,
            ),
            plan,
            settings,
        )
    return _stream_with_fallback(deltas, fallback)


def _stream_with_fallback(
    deltas: Generator[str, None, EstimationResult], fallback: FallbackInfo | None
) -> Generator[str, None, EstimationResult]:
    result = yield from deltas
    return _with_fallback(result, fallback)


def _fallback_stream(
    first: Generator[str, None, EstimationResult],
    targets: list[Settings],
    description: str,
    *,
    use_examples: bool,
    parameters: PromptParameters,
    prompt_version: str,
    evaluate: bool,
    use_cache: bool,
) -> Generator[str, None, EstimationResult]:
    """Walk the targets for a stream: move to the next one only when the current stream fails,
    for an eligible reason, before yielding any text. A closed stream never moves on: the
    consumer's GeneratorExit reaches the outer `finally`, which closes the current stream."""
    failed: list[FailedAttempt] = []
    current = first
    index = 0
    try:
        while True:
            target = targets[index]
            yielded = False
            try:
                while True:
                    delta = next(current)  # StopIteration(result) or LLMUpstreamError
                    yielded = True
                    yield delta
            except StopIteration as stop:
                return stop.value
            except LLMUpstreamError as error:
                failed.append(FailedAttempt(target.llm_provider, target.llm_model, error.reason))
                last = index == len(targets) - 1
                if yielded or last or error.reason not in FALLBACK_REASONS:
                    raise
                _log_fallback(target, targets[index + 1], error, streamed=True)
                current.close()  # the failed stream is already finished; closing is a no-op
                index += 1
                current = _attempt_stream(
                    description,
                    targets[index],
                    use_examples=use_examples,
                    parameters=parameters,
                    prompt_version=prompt_version,
                    evaluate=evaluate,
                    use_cache=use_cache,
                    fallback=_fallback_info(targets[0], failed),
                )
    finally:
        current.close()


# --------------------------------------------------------------------------- public API


def generate_estimation(
    description: str,
    settings: Settings | None = None,
    *,
    use_examples: bool = True,
    parameters: PromptParameters = DEFAULT_PROMPT_PARAMETERS,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    evaluate: bool = True,
    provider: str | None = None,
    model: str | None = None,
    use_cache: bool = True,
) -> EstimationResult:
    """Generate a software estimation for a project description.

    `parameters` (project type, detail level, output format) shape the prompt; the evaluation
    runs only for the table format with medium or detailed detail. Request options: `use_examples=False` sends the system prompt without the CAG examples,
    `evaluate=False` skips the automatic evaluation, `provider` overrides `LLM_PROVIDER` (its
    API key must be configured), and `model` overrides the provider's default model
    (`LLM_MODEL` for the configured provider) with a catalog model of that provider.
    `use_cache=False` skips the response cache lookup, calls the LLM and replaces the cached
    entry (when a cache is configured, `REDIS_URL`); a hit costs nothing and reports what it
    saved (`cache_status`, `cache_saved`). With `LLM_PROVIDERS`, a failure another provider may
    fix (`FALLBACK_REASONS`) moves the request to the next listed provider; the result then
    reports who answered and `fallback`.

    Raises:
        ValueError: the description is empty.
        UnknownPromptVersionError: `prompt_version` is not an existing version.
        UnsupportedModelError: `model` is not a catalog model of the request's provider.
        ProviderNotConfiguredError: the request's provider has no API key configured.
        UnsupportedProviderError: the request's provider is not implemented yet.
        LLMUpstreamError: the LLM API failed (see `retryable`).
        IncompleteEstimationError: the model returned no usable estimation.
    """
    configured = settings or get_settings()
    check_version(prompt_version)  # UnknownPromptVersionError before any request
    requested = _prepare(description, configured, provider, model, parameters, prompt_version)
    targets = [requested, *_fallback_targets(configured, requested)]
    failed: list[FailedAttempt] = []
    for index, target in enumerate(targets):
        try:
            return _attempt(
                description,
                target,
                use_examples=use_examples,
                parameters=parameters,
                prompt_version=prompt_version,
                evaluate=evaluate,
                use_cache=use_cache,
                fallback=_fallback_info(requested, failed),
            )
        except LLMUpstreamError as error:
            failed.append(FailedAttempt(target.llm_provider, target.llm_model, error.reason))
            last = index == len(targets) - 1
            if last or error.reason not in FALLBACK_REASONS:
                raise
            _log_fallback(target, targets[index + 1], error, streamed=False)
    raise AssertionError("unreachable: the last target returns or raises")


def stream_estimation(
    description: str,
    settings: Settings | None = None,
    *,
    use_examples: bool = True,
    parameters: PromptParameters = DEFAULT_PROMPT_PARAMETERS,
    prompt_version: str = DEFAULT_PROMPT_VERSION,
    evaluate: bool = True,
    provider: str | None = None,
    model: str | None = None,
    use_cache: bool = True,
) -> EstimationStream:
    """Stream a software estimation: same arguments, request and result as
    `generate_estimation()`, delivered as text deltas.

    The checks run now, before any request (no request is sent until the first delta is
    asked for):

    Raises:
        ValueError: the description is empty.
        UnknownPromptVersionError: `prompt_version` is not an existing version.
        UnsupportedModelError: `model` is not a catalog model of the request's provider.
        ProviderNotConfiguredError: the request's provider has no API key configured.
        UnsupportedProviderError: the request's provider is not implemented yet.

    Raised while iterating the returned `EstimationStream`:
        LLMUpstreamError: the LLM API failed, when opening or partway (see `retryable`).
        IncompleteEstimationError: the model returned no usable estimation.
    """
    configured = settings or get_settings()
    check_version(prompt_version)  # UnknownPromptVersionError before any request
    requested = _prepare(description, configured, provider, model, parameters, prompt_version)
    options = {
        "use_examples": use_examples,
        "parameters": parameters,
        "prompt_version": prompt_version,
        "evaluate": evaluate,
        "use_cache": use_cache,
    }
    # The requested target's cache lookup happens now, with the other checks: a hit is known
    # before the first delta, and a slow cache never shows as a stall inside the stream.
    first = _attempt_stream(description, requested, fallback=None, **options)
    targets = [requested, *_fallback_targets(configured, requested)]
    if len(targets) == 1:
        return EstimationStream(first)
    return EstimationStream(_fallback_stream(first, targets, description, **options))
