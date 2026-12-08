"""Data about calling an LLM provider: its registration and the metadata of one call.

`ProviderInfo` is the value type of `app.services.llm_service.PROVIDERS`; `CallInfo` is what the
service logs about each provider call (never the prompt, the transcription or the answer).
"""

from dataclasses import dataclass


@dataclass(frozen=True)
class ProviderInfo:
    """What a LiteLLM call needs for one provider: its model prefix and API key setting."""

    prefix: str  # LiteLLM model prefix: "<prefix>/<model>"
    key_field: str  # Settings field holding the provider's API key


@dataclass(frozen=True)
class CallInfo:
    """Metadata of one provider call, logged with its outcome (never the prompt or the text)."""

    provider: str
    model: str
    model_snapshot: str | None
    provider_request_id: str | None
    stop_reason: str | None
    transcription_chars: int
    llm_duration_ms: float
    streamed: bool = False
    first_token_ms: float | None = None
