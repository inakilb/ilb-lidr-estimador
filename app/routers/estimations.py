"""HTTP routes for software estimations.

`POST /estimate` receives a meeting transcription and returns the estimation generated
by `app.services.llm_service`. The app includes this router with the `/api/v1` prefix,
so the route is served at `POST /api/v1/estimate`. The request and response models live
in `app.schemas.estimation`.

Service errors are mapped to HTTP status codes:

- `UnsupportedModelError` -> 422
- `ProviderNotConfiguredError` -> 422
- `UnsupportedProviderError` -> 501
- `LLMUpstreamError` (retryable) -> 503 with `Retry-After`
- `LLMUpstreamError` (not retryable) -> 502
- `IncompleteEstimationError` -> 502
- invalid configuration -> 500
"""

from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import ValidationError

from app.config import Settings, describe_config_error, get_settings
from app.logging_config import get_logger
from app.schemas.estimation import ErrorResponse, EstimationRequest, EstimationResponse
from app.services.llm_service import (
    IncompleteEstimationError,
    LLMServiceError,
    LLMUpstreamError,
    ProviderNotConfiguredError,
    UnsupportedModelError,
    UnsupportedProviderError,
    generate_estimation,
)

log = get_logger(__name__)

# The service already logs these failures (llm_request_failed, estimation_incomplete) with
# their details; the router only records the HTTP mapping for them.
_LOGGED_BY_SERVICE = (LLMUpstreamError, IncompleteEstimationError)

router = APIRouter(tags=["estimations"])

RETRY_AFTER_SECONDS = 30


# --------------------------------------------------------------------------- dependencies


def settings_dependency() -> Settings:
    """Provide the settings; an invalid configuration becomes a 500 with a safe message."""
    try:
        return get_settings()
    except ValidationError as e:
        problems = describe_config_error(e)
        log.error("invalid_configuration", problems=problems)
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=f"Service misconfigured: {problems}",
        ) from None


def _to_http_exception(error: LLMServiceError) -> HTTPException:
    """Translate a service error into the HTTP error the client receives."""
    headers = None
    if isinstance(error, (UnsupportedModelError, ProviderNotConfiguredError)):
        status_code = status.HTTP_422_UNPROCESSABLE_CONTENT
    elif isinstance(error, UnsupportedProviderError):
        status_code = status.HTTP_501_NOT_IMPLEMENTED
    elif isinstance(error, LLMUpstreamError) and error.retryable:
        status_code = status.HTTP_503_SERVICE_UNAVAILABLE
        headers = {"Retry-After": str(RETRY_AFTER_SECONDS)}
    else:  # non-retryable upstream failure or incomplete estimation
        status_code = status.HTTP_502_BAD_GATEWAY
    details = {} if isinstance(error, _LOGGED_BY_SERVICE) else {"error": str(error)}
    log.warning(
        "estimation_failed", status_code=status_code, error_type=type(error).__name__, **details
    )
    return HTTPException(status_code=status_code, detail=str(error), headers=headers)


# --------------------------------------------------------------------------- routes


@router.post(
    "/estimate",
    response_model=EstimationResponse,
    summary="Generate a software estimation from a meeting transcription",
    description=(
        "Sends the transcription to the LLM together with the static example estimations "
        "(CAG) and returns the generated estimation in Spanish, with token usage and cost."
    ),
    responses={
        status.HTTP_500_INTERNAL_SERVER_ERROR: {
            "model": ErrorResponse,
            "description": "Service misconfigured.",
        },
        status.HTTP_501_NOT_IMPLEMENTED: {
            "model": ErrorResponse,
            "description": "LLM provider not implemented.",
        },
        status.HTTP_502_BAD_GATEWAY: {
            "model": ErrorResponse,
            "description": "The LLM provider failed (invalid key, no credits, model not found) "
            "or returned an unusable estimation.",
        },
        status.HTTP_503_SERVICE_UNAVAILABLE: {
            "model": ErrorResponse,
            "description": "The LLM provider is temporarily unavailable; retry after `Retry-After` seconds.",
        },
    },
)
def estimate(
    request: EstimationRequest,
    settings: Settings = Depends(settings_dependency),
) -> EstimationResponse:
    """Generate the estimation for the request's transcription."""
    try:
        result = generate_estimation(
            request.transcription,
            settings,
            use_examples=request.use_examples,
            evaluate=request.evaluate,
            provider=request.provider,
            model=request.model,
            use_cache=request.use_cache,
        )
    except LLMServiceError as e:
        raise _to_http_exception(e) from e
    return EstimationResponse.from_result(result)
