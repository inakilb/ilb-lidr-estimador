"""Model catalog: single source of truth, consistent, fifteen models (spec: model-catalog)."""

import re
from datetime import date

import pytest

from app import model_catalog
from app.model_catalog import DEFAULT_MODELS, MODEL_PATTERNS, MODELS, ModelPrices
from helpers import REPO_ROOT

CLAUDE_LOW = {"output_config": {"effort": "low"}}
LOW = {"reasoning_effort": "low"}

# The fifteen models, in catalog order (by provider, cheap to frontier), with their base prices
# (input, output, cache write, cache read) and request options. The first four are the values
# used before the catalog was extracted.
EXPECTED = {
    "claude-haiku-4-5": ("anthropic", (1.00, 5.00, 1.25, 0.10), {}),
    "claude-haiku-5-5": ("anthropic", (0.10, 0.50, 0.125, 0.01), CLAUDE_LOW),
    "claude-sonnet-5-5": ("anthropic", (2.00, 10.00, 2.50, 0.10), CLAUDE_LOW),
    "claude-sonnet-5": ("anthropic", (2.00, 10.00, 2.50, 0.20), CLAUDE_LOW),
    "claude-opus-5-5": ("anthropic", (4.00, 20.00, 5.00, 0.20), CLAUDE_LOW),
    "gpt-4o-mini": ("openai", (0.15, 0.60, 0.15, 0.075), {}),
    "gpt-6-luna": ("openai", (0.10, 0.50, 0.125, 0.01), LOW),
    "gpt-6.2-sol": ("openai", (2.00, 10.00, 2.50, 0.10), LOW),
    "gpt-6.1-sol": ("openai", (2.00, 10.00, 2.50, 0.10), LOW),
    "gpt-6.2-astra": ("openai", (8.00, 40.00, 10.00, 0.40), LOW),
    "gemini-3.5-flash-lite": ("gemini", (0.30, 2.50, 0.30, 0.03), {}),
    "gemini-3.1-flash-lite": ("gemini", (0.25, 1.50, 0.25, 0.025), {}),
    "gemini-4-hydrogen": ("gemini", (1.50, 7.50, 1.50, 0.075), LOW),
    "gemini-3.8-flash": ("gemini", (0.75, 3.75, 0.75, 0.075), LOW),
    "gemini-4-carbon": ("gemini", (4.00, 20.00, 4.00, 0.20), LOW),
}


def test_catalog_models_prices_and_options_in_order():
    assert list(MODELS) == list(EXPECTED)  # by provider, cheap to frontier
    for model, (provider, prices, options) in EXPECTED.items():
        info = MODELS[model]
        assert info.provider == provider
        assert info.prices == ModelPrices(*prices)
        assert model_catalog.request_options(model) == options


def test_five_models_per_provider():
    for provider in ("anthropic", "openai", "gemini"):
        assert sum(info.provider == provider for info in MODELS.values()) == 5


def test_defaults_and_patterns():
    assert DEFAULT_MODELS == {
        "anthropic": "claude-haiku-4-5",
        "openai": "gpt-4o-mini",
        "gemini": "gemini-3.5-flash-lite",
    }
    assert MODEL_PATTERNS == {
        "openai": r"^(gpt-|o\d)",
        "anthropic": r"^claude-",
        "gemini": r"^gemini-",
    }


def test_dated_price_change_of_gemini_3_8_flash():
    before = model_catalog.prices("gemini-3.8-flash", date(2026, 12, 31))
    after = model_catalog.prices("gemini-3.8-flash", date(2027, 1, 1))
    assert (before.input, before.output) == (0.75, 3.75)
    assert (after.input, after.output, after.cache_read) == (1.50, 7.50, 0.15)
    # Models without changes keep their base prices on any day.
    assert model_catalog.prices("gpt-6-luna", date(2030, 1, 1)) == MODELS["gpt-6-luna"].prices


@pytest.mark.parametrize("model", sorted(MODELS))
def test_dated_prices_are_ordered_and_non_negative(model):
    days = [day for day, _ in MODELS[model].price_changes]
    assert days == sorted(days)
    for _, prices in MODELS[model].price_changes:
        assert all(isinstance(v, int | float) and v >= 0 for v in vars(prices).values())


@pytest.mark.parametrize("provider", sorted(DEFAULT_MODELS))
def test_default_model_belongs_to_its_provider(provider):
    default = DEFAULT_MODELS[provider]
    assert default in MODELS and MODELS[default].provider == provider


@pytest.mark.parametrize("model", sorted(MODELS))
def test_model_matches_only_its_own_provider_pattern(model):
    matching = {p for p, pattern in MODEL_PATTERNS.items() if re.match(pattern, model)}
    assert matching == {MODELS[model].provider}


@pytest.mark.parametrize("model", sorted(MODELS))
def test_prices_are_complete_and_non_negative(model):
    prices = MODELS[model].prices
    assert all(isinstance(v, int | float) and v >= 0 for v in vars(prices).values())


def test_unknown_model_has_no_options_and_no_price():
    assert model_catalog.request_options("some-other-model") == {}
    assert model_catalog.prices("some-other-model") is None


def test_request_options_returns_a_deep_copy():
    options = model_catalog.request_options("claude-haiku-5-5")
    options["output_config"]["effort"] = "max"
    assert model_catalog.request_options("claude-haiku-5-5") == {"output_config": {"effort": "low"}}


@pytest.mark.parametrize("path", ["app/config.py", "app/services/llm_service.py"])
def test_no_model_tables_outside_the_catalog(path):
    source = (REPO_ROOT / path).read_text()
    for name in ("DEFAULT_MODELS:", "MODEL_PATTERNS:", "MODEL_REQUEST_OPTIONS", "MODEL_PRICES"):
        assert name not in source, f"{path} still defines {name}"
