"""Contract-first trusted registry tests; submission and dispatch remain separate.

T012 seams: Mail237/242. Missing products fail in test execution, preserving
collection and requirement selectors. Fixtures declare inputs, never a registry.
"""

import copy
import importlib
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import pytest

from workflow_platform.domain.models import Sha256, TemplateIdentity


@dataclass
class TrustedTemplate:
    """Declare trusted repository input with JSON metadata and separate code."""

    identity: TemplateIdentity
    parameter_schema: dict[str, Any]
    manifest: dict[str, Any]
    stage_callables: tuple[Callable[[], None], ...]


def declaration(version: str = "1", *, mode: str = "review") -> TrustedTemplate:
    """Supply distinguishable exact versions with independently chosen schemas."""
    def stage() -> None:
        raise AssertionError("Registry operations must not execute a stage")

    return TrustedTemplate(
        TemplateIdentity("fixture", Sha256(version * 64), Sha256("a" * 64)),
        {
            "type": "object", "additionalProperties": False,
            "required": ["mode", "count"],
            "properties": {
                "mode": {"type": "string", "enum": [mode]},
                "count": {"type": "integer", "minimum": 1, "maximum": 3},
                "labels": {"type": "array", "items": {"type": "string"}},
            },
        },
        {
            "schema_version": 1, "display_name": "Fixture",
            "stages": [{
                "stage_key": "prepare", "task_key": "agent",
                "adapter_kind": "agent", "inputs": [], "output_slots": [],
                "retry_policy": {"total_attempts": 1, "retry_delay_seconds": 0,
                                 "timeout_seconds": 10},
            }],
            "gate_definitions": [{"gate_key": "check",
                                  "definition_sha256": version * 64}],
            "review_points": [{"review_key": "final", "gate_keys": ["check"]}],
        },
        (stage,),
    )


def registry() -> Any:
    """Require the real registry during the test, not during collection."""
    try:
        module = importlib.import_module("workflow_platform.workflows.registry")
    except ModuleNotFoundError as error:
        pytest.fail(
            f"F005-SW-001/012: registered exact-version validation is unavailable "
            f"because product module {error.name} is absent", pytrace=False,
        )
    factory = getattr(module, "WorkflowRegistry", None)
    if not callable(factory):
        pytest.fail("F005-SW-001: product WorkflowRegistry is absent", pytrace=False)
    return factory()


def test_F005_SW_001_registered_version_and_schema() -> None:
    """F005-SW-001 accepts a registered version and valid schema parameters.

    @relation(F005-SW-001, scope=function, role=Test)
    """
    product = registry()
    template = declaration()
    product.register(template)
    resolved = product.resolve("fixture", "1" * 64)
    assert resolved.identity == template.identity
    assert resolved.parameter_schema == template.parameter_schema
    assert resolved.manifest == template.manifest
    assert product.validate_parameters(
        "fixture", "1" * 64, {"mode": "review", "count": 1}
    ) == {"mode": "review", "count": 1}


@pytest.mark.parametrize("parameters", [
    {}, {"mode": "review"}, {"mode": "other", "count": 1},
    {"mode": "review", "count": 0}, {"mode": "review", "count": 4},
    {"mode": "review", "count": True}, {"mode": "review", "count": "1"},
    {"mode": "review", "count": 1, "unknown": True},
    {"mode": "review", "count": 1, "labels": [42]},
])
def test_F005_SW_001_invalid_parameters(parameters: dict[str, Any]) -> None:
    """F005-SW-001 rejects missing, extra, coerced and schema-invalid values.

    @relation(F005-SW-001, scope=function, role=Test)
    """
    product = registry()
    product.register(declaration())
    with pytest.raises((ValueError, RuntimeError)):
        product.validate_parameters("fixture", "1" * 64, parameters)


def test_F005_SW_001_unknown_template() -> None:
    """F005-SW-001 refuses an unregistered identifier despite a known digest.

    @relation(F005-SW-001, scope=function, role=Test)
    """
    product = registry()
    product.register(declaration())
    with pytest.raises((ValueError, RuntimeError)):
        product.resolve("not-registered", "1" * 64)


def test_F005_SW_001_F005_SW_012_unavailable_pinned_version() -> None:
    """F005-SW-001/F005-SW-012 refuse latest substitution for an absent pin.

    @relation(F005-SW-001, scope=function, role=Test)
    @relation(F005-SW-012, scope=function, role=Test)
    """
    product = registry()
    product.register(declaration("2", mode="new"))
    with pytest.raises((ValueError, RuntimeError)) as caught:
        product.resolve("fixture", "1" * 64)
    assert getattr(caught.value, "code", None) == "VERSION_UNAVAILABLE"
    assert product.resolve("fixture", "2" * 64).identity.version_sha256 == "2" * 64


def test_F005_SW_001_F005_SW_012_new_registration_retains_old_schema() -> None:
    """F005-SW-001/F005-SW-012 retain genuinely distinct versioned schemas.

    @relation(F005-SW-001, scope=function, role=Test)
    @relation(F005-SW-012, scope=function, role=Test)
    """
    product = registry()
    old = declaration()
    product.register(old)
    product.register(declaration("2", mode="new"))
    assert product.resolve("fixture", "1" * 64).identity == old.identity
    assert product.validate_parameters(
        "fixture", "1" * 64, {"mode": "review", "count": 3}
    ) == {"mode": "review", "count": 3}
    with pytest.raises((ValueError, RuntimeError)):
        product.validate_parameters("fixture", "1" * 64, {"mode": "new", "count": 1})
    assert product.validate_parameters(
        "fixture", "2" * 64, {"mode": "new", "count": 1}
    ) == {"mode": "new", "count": 1}


def test_F005_SW_001_F005_SW_012_version_cannot_be_replaced() -> None:
    """F005-SW-001/F005-SW-012 reject different metadata under the same pin.

    @relation(F005-SW-001, scope=function, role=Test)
    @relation(F005-SW-012, scope=function, role=Test)
    """
    product = registry()
    original = declaration()
    expected = copy.deepcopy(original.manifest)
    product.register(original)
    replacement = declaration(mode="changed")
    replacement.manifest["gate_definitions"][0]["definition_sha256"] = "b" * 64
    with pytest.raises((ValueError, RuntimeError)):
        product.register(replacement)
    assert product.resolve("fixture", "1" * 64).manifest == expected
    assert product.validate_parameters(
        "fixture", "1" * 64, {"mode": "review", "count": 1}
    )["mode"] == "review"


def test_F005_SW_001_validated_parameters_are_detached() -> None:
    """F005-SW-001 returns validated nested input without retaining caller aliases.

    @relation(F005-SW-001, scope=function, role=Test)
    """
    product = registry()
    product.register(declaration())
    parameters: dict[str, Any] = {"mode": "review", "count": 1, "labels": ["old"]}
    validated = product.validate_parameters("fixture", "1" * 64, parameters)
    parameters["labels"].append("caller-change")
    assert validated == {"mode": "review", "count": 1, "labels": ["old"]}
