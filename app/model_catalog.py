"""Catalog of supported LLM models: the single place to add or change a model.

Each entry records the model's provider, its list prices and the extra request options
the service sends with it. Each provider also has a default model (used when `LLM_MODEL`
is not set) and a model-name pattern (to reject an `LLM_MODEL` of another provider).

Used by `app.config` (defaults, patterns) and `app.services.llm_service` (options,
prices). This module imports nothing from `app`, so both can depend on it.

To add a model of an existing provider, add one entry to `MODELS`. To add a provider,
also add its default model and name pattern here (and see `app.services.llm_service`).
"""

from copy import deepcopy
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class ModelPrices:
    """List prices in USD per million tokens, used for the cost estimate only."""

    input: float
    output: float
    cache_write: float
    cache_read: float


@dataclass(frozen=True)
class ModelInfo:
    """A supported model: its provider, prices and extra request options."""

    provider: str
    prices: ModelPrices
    request_options: dict[str, Any] = field(default_factory=dict)


MODELS: dict[str, ModelInfo] = {
    # Anthropic. Haiku 4.5 rejects `effort` and keeps thinking off (no extras).
    "claude-haiku-4-5": ModelInfo(
        provider="anthropic",
        prices=ModelPrices(input=1.00, output=5.00, cache_write=1.25, cache_read=0.10),
    ),
    # Haiku 5.5 reasons by default: low effort keeps cost and latency down.
    # Prices are the rates for prompts up to 100K tokens, which always applies here.
    "claude-haiku-5-5": ModelInfo(
        provider="anthropic",
        prices=ModelPrices(input=0.10, output=0.50, cache_write=0.125, cache_read=0.01),
        request_options={"output_config": {"effort": "low"}},
    ),
    # OpenAI. gpt-4o-mini does not reason (no extras). OpenAI charges no premium for
    # cache writes, so they are priced as normal input.
    "gpt-4o-mini": ModelInfo(
        provider="openai",
        prices=ModelPrices(input=0.15, output=0.60, cache_write=0.15, cache_read=0.075),
    ),
    # GPT-6 Luna reasons by default: low effort keeps cost and latency down.
    "gpt-6-luna": ModelInfo(
        provider="openai",
        prices=ModelPrices(input=0.10, output=0.50, cache_write=0.125, cache_read=0.01),
        request_options={"reasoning_effort": "low"},
    ),
}

# Economy model used for each provider when LLM_MODEL is not set.
DEFAULT_MODELS: dict[str, str] = {
    "openai": "gpt-4o-mini",
    "anthropic": "claude-haiku-4-5",
}

# Model-name patterns that clearly belong to each provider. An explicit LLM_MODEL that
# matches another provider's pattern is rejected; names matching none are accepted.
MODEL_PATTERNS: dict[str, str] = {
    "openai": r"^(gpt-|o\d)",
    "anthropic": r"^claude-",
}


def request_options(model: str) -> dict[str, Any]:
    """Extra request options for a model (a copy); empty for models not in the catalog."""
    info = MODELS.get(model)
    return deepcopy(info.request_options) if info else {}


def prices(model: str) -> ModelPrices | None:
    """List prices for a model, or None for models not in the catalog."""
    info = MODELS.get(model)
    return info.prices if info else None
