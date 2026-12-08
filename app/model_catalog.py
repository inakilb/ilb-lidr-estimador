"""Catalog of supported LLM models: the single place to add or change a model.

Each entry records the model's provider, its list prices (with any announced, dated price
change) and the extra request options the service sends with it. Each provider also has a
default model (used when neither `LLM_MODEL` nor its model list sets one) and a model-name
pattern (to reject an `LLM_MODEL` of another provider).

Used by `app.config` (defaults, patterns) and `app.services.llm_service` (options,
prices). This module imports nothing from `app`, so both can depend on it.

To add a model of an existing provider, add one entry to `MODELS`. To add a provider,
also add its default model and name pattern here (and see `app.services.llm_service`).
"""

from copy import deepcopy
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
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
    """A supported model: its provider, prices and extra request options.

    `price_changes` lists announced price changes as (first day, prices), in date order: from
    that day (UTC) on, those prices apply instead of `prices`.
    """

    provider: str
    prices: ModelPrices
    request_options: dict[str, Any] = field(default_factory=dict)
    price_changes: tuple[tuple[date, ModelPrices], ...] = ()


# Low effort for every model that thinks by default: the estimation is a structured writing
# task, and thinking tokens are billed as output.
_CLAUDE_LOW_EFFORT = {"output_config": {"effort": "low"}}
# OpenAI's reasoning effort; for Gemini 3+ LiteLLM sends it as `thinkingLevel: low`.
_LOW_REASONING = {"reasoning_effort": "low"}

# Prices read on 2026-12-07 from each provider's official pricing page. Models are listed by
# provider, from cheap to frontier: that order is what a provider offers when its model list
# (ANTHROPIC_MODELS, OPENAI_MODELS, GEMINI_MODELS) is empty.
MODELS: dict[str, ModelInfo] = {
    # --- Anthropic. Haiku 4.5 rejects `effort` and keeps thinking off (no extras).
    "claude-haiku-4-5": ModelInfo(
        provider="anthropic",
        prices=ModelPrices(input=1.00, output=5.00, cache_write=1.25, cache_read=0.10),
    ),
    # Haiku 5.5 reasons by default: low effort keeps cost and latency down.
    # Prices are the rates for prompts up to 100K tokens, which always applies here.
    "claude-haiku-5-5": ModelInfo(
        provider="anthropic",
        prices=ModelPrices(input=0.10, output=0.50, cache_write=0.125, cache_read=0.01),
        request_options=_CLAUDE_LOW_EFFORT,
    ),
    # Sonnet 5.5 and Opus 5.5 read the prompt cache at 0.05x the input price.
    "claude-sonnet-5-5": ModelInfo(
        provider="anthropic",
        prices=ModelPrices(input=2.00, output=10.00, cache_write=2.50, cache_read=0.10),
        request_options=_CLAUDE_LOW_EFFORT,
    ),
    "claude-sonnet-5": ModelInfo(
        provider="anthropic",
        prices=ModelPrices(input=2.00, output=10.00, cache_write=2.50, cache_read=0.20),
        request_options=_CLAUDE_LOW_EFFORT,
    ),
    "claude-opus-5-5": ModelInfo(
        provider="anthropic",
        prices=ModelPrices(input=4.00, output=20.00, cache_write=5.00, cache_read=0.20),
        request_options=_CLAUDE_LOW_EFFORT,
    ),
    # --- OpenAI. gpt-4o-mini does not reason (no extras). OpenAI charges no premium for
    # cache writes on it, so they are priced as normal input.
    "gpt-4o-mini": ModelInfo(
        provider="openai",
        prices=ModelPrices(input=0.15, output=0.60, cache_write=0.15, cache_read=0.075),
    ),
    # GPT-6 models reason by default: low effort keeps cost and latency down (gpt-6.2-sol
    # rejects `none`). Short-context rates (up to 272K input tokens), which always apply here.
    "gpt-6-luna": ModelInfo(
        provider="openai",
        prices=ModelPrices(input=0.10, output=0.50, cache_write=0.125, cache_read=0.01),
        request_options=_LOW_REASONING,
    ),
    "gpt-6.2-sol": ModelInfo(
        provider="openai",
        prices=ModelPrices(input=2.00, output=10.00, cache_write=2.50, cache_read=0.10),
        request_options=_LOW_REASONING,
    ),
    "gpt-6.1-sol": ModelInfo(
        provider="openai",
        prices=ModelPrices(input=2.00, output=10.00, cache_write=2.50, cache_read=0.10),
        request_options=_LOW_REASONING,
    ),
    "gpt-6.2-astra": ModelInfo(
        provider="openai",
        prices=ModelPrices(input=8.00, output=40.00, cache_write=10.00, cache_read=0.40),
        request_options=_LOW_REASONING,
    ),
    # --- Gemini. Caching is implicit: no write premium (cache writes priced as input), cache
    # reads at the context-caching rate; storage applies only to explicit caches (unused).
    # Flash-Lite thinks at `minimal` by default, already below low: no option.
    "gemini-3.5-flash-lite": ModelInfo(
        provider="gemini",
        prices=ModelPrices(input=0.30, output=2.50, cache_write=0.30, cache_read=0.03),
    ),
    "gemini-3.1-flash-lite": ModelInfo(
        provider="gemini",
        prices=ModelPrices(input=0.25, output=1.50, cache_write=0.25, cache_read=0.025),
    ),
    "gemini-4-hydrogen": ModelInfo(
        provider="gemini",
        prices=ModelPrices(input=1.50, output=7.50, cache_write=1.50, cache_read=0.075),
        request_options=_LOW_REASONING,
    ),
    # Introductory prices until 2026-12-31; Google doubles them on 2027-01-01.
    "gemini-3.8-flash": ModelInfo(
        provider="gemini",
        prices=ModelPrices(input=0.75, output=3.75, cache_write=0.75, cache_read=0.075),
        request_options=_LOW_REASONING,
        price_changes=(
            (
                date(2027, 1, 1),
                ModelPrices(input=1.50, output=7.50, cache_write=1.50, cache_read=0.15),
            ),
        ),
    ),
    "gemini-4-carbon": ModelInfo(
        provider="gemini",
        prices=ModelPrices(input=4.00, output=20.00, cache_write=4.00, cache_read=0.20),
        request_options=_LOW_REASONING,
    ),
}

# Economy model used for each provider when neither LLM_MODEL nor its model list sets one.
DEFAULT_MODELS: dict[str, str] = {
    "anthropic": "claude-haiku-4-5",
    "openai": "gpt-4o-mini",
    "gemini": "gemini-3.5-flash-lite",
}

# Model-name patterns that clearly belong to each provider. An explicit LLM_MODEL that
# matches another provider's pattern is rejected; names matching none are accepted.
MODEL_PATTERNS: dict[str, str] = {
    "openai": r"^(gpt-|o\d)",
    "anthropic": r"^claude-",
    "gemini": r"^gemini-",
}


def request_options(model: str) -> dict[str, Any]:
    """Extra request options for a model (a copy); empty for models not in the catalog."""
    info = MODELS.get(model)
    return deepcopy(info.request_options) if info else {}


def prices(model: str, on: date | None = None) -> ModelPrices | None:
    """List prices for a model on a day (default: today, UTC), or None for models not in the
    catalog: the latest dated change on or before that day, else the base prices."""
    info = MODELS.get(model)
    if info is None:
        return None
    day = on or datetime.now(UTC).date()
    current = info.prices
    for start, changed in info.price_changes:
        if start <= day:
            current = changed
    return current
