"""Model catalog: single source of truth, consistent, same values as before (spec: model-catalog)."""

import re

import pytest

from app import model_catalog
from app.model_catalog import DEFAULT_MODELS, MODEL_PATTERNS, MODELS, ModelPrices
from helpers import REPO_ROOT

# Values the service and config used before the catalog was extracted.
EXPECTED = {
    "claude-haiku-4-5": ("anthropic", (1.00, 5.00, 1.25, 0.10), {}),
    "claude-haiku-5-5": (
        "anthropic",
        (0.10, 0.50, 0.125, 0.01),
        {"output_config": {"effort": "low"}},
    ),
    "gpt-4o-mini": ("openai", (0.15, 0.60, 0.15, 0.075), {}),
    "gpt-6-luna": ("openai", (0.10, 0.50, 0.125, 0.01), {"reasoning_effort": "low"}),
}


def test_catalog_has_the_same_models_prices_and_options():
    assert set(MODELS) == set(EXPECTED)
    for model, (provider, prices, options) in EXPECTED.items():
        info = MODELS[model]
        assert info.provider == provider
        assert info.prices == ModelPrices(*prices)
        assert model_catalog.request_options(model) == options


def test_defaults_and_patterns_unchanged():
    assert DEFAULT_MODELS == {"openai": "gpt-4o-mini", "anthropic": "claude-haiku-4-5"}
    assert MODEL_PATTERNS == {"openai": r"^(gpt-|o\d)", "anthropic": r"^claude-"}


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
