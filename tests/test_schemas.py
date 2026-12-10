"""Where the data classes live and what app/schemas depends on (spec: api-schemas)."""

import ast
import dataclasses
import subprocess
import sys

import pytest

from app.schemas.providers import CallInfo, ProviderInfo
from app.schemas.results import (
    CachedCall,
    EstimationEvaluation,
    EstimationResult,
    FailedAttempt,
    FallbackInfo,
)
from helpers import REPO_ROOT

SCHEMAS_DIR = REPO_ROOT / "app" / "schemas"
SERVICES_DIR = REPO_ROOT / "app" / "services"
MOVED = {
    "EstimationResult",
    "EstimationEvaluation",
    "FallbackInfo",
    "FailedAttempt",
    "CachedCall",
    "ProviderInfo",
    "CallInfo",
}


def _imported_modules(path) -> set[str]:
    tree = ast.parse(path.read_text())
    names = {n.module for n in ast.walk(tree) if isinstance(n, ast.ImportFrom) and n.module}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names |= {alias.name for alias in node.names}
    return names


def test_importing_the_api_contract_loads_no_service():
    # A fresh interpreter: the test process itself has the services loaded already.
    code = (
        "import sys, app.schemas.estimation\n"
        "loaded = sorted(m for m in sys.modules if m.startswith('app.services') or m == 'litellm')\n"
        "assert not loaded, loaded\n"
    )
    result = subprocess.run(
        [sys.executable, "-c", code], cwd=REPO_ROOT, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("path", sorted(SCHEMAS_DIR.glob("*.py")), ids=lambda p: p.name)
def test_schemas_never_import_services(path):
    services = {m for m in _imported_modules(path) if m.startswith("app.services")}
    assert not services, f"{path.name} imports {services}"


@pytest.mark.parametrize("name", ["llm_service.py", "evaluation.py"])
def test_services_define_no_shared_data_classes(name):
    tree = ast.parse((SERVICES_DIR / name).read_text())
    defined = {n.name for n in ast.walk(tree) if isinstance(n, ast.ClassDef)}
    assert not defined & MOVED


@pytest.mark.parametrize(
    "cls",
    [
        EstimationResult,
        EstimationEvaluation,
        FallbackInfo,
        FailedAttempt,
        CachedCall,
        ProviderInfo,
        CallInfo,
    ],
    ids=lambda c: c.__name__,
)
def test_moved_classes_are_frozen_dataclasses(cls):
    assert dataclasses.is_dataclass(cls)
    assert cls.__dataclass_params__.frozen


def test_estimation_result_fields_and_defaults_unchanged():
    fields = {f.name: f.default for f in dataclasses.fields(EstimationResult)}
    assert list(fields) == [
        "estimation",
        "model",
        "provider",
        "input_tokens",
        "output_tokens",
        "cache_read_input_tokens",
        "cache_creation_input_tokens",
        "estimated_cost_usd",
        "use_examples",
        "evaluation",
        "llm_duration_ms",
        "first_token_ms",
        "cache_status",
        "cache_saved",
        "fallback",
        "prompt_version",
        "parameters",
    ]
    assert fields["use_examples"] is True
    assert fields["cache_status"] == "disabled"
    assert fields["evaluation"] is fields["cache_saved"] is fields["fallback"] is None


def test_properties_kept():
    fallback = FallbackInfo("anthropic", "claude-haiku-4-5", "timeout", ())
    assert fallback.requested == "anthropic/claude-haiku-4-5"
    evaluation = EstimationEvaluation(True, 0.5, checks={"a": True, "b": False, "c": None})
    assert evaluation.failed == ["b"]


def test_parameters_module_uses_only_the_standard_library():
    imported = _imported_modules(SCHEMAS_DIR / "parameters.py")
    assert imported <= set(sys.stdlib_module_names), imported - set(sys.stdlib_module_names)
