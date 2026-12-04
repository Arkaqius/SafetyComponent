"""Contract-first immutable evidence bindings, without infrastructure processes."""

import copy
import hashlib
import importlib
import json
from collections.abc import Callable
from types import ModuleType
from typing import Any

import pytest


@pytest.fixture
def bindings() -> ModuleType:
    """Import the missing product at execution, preserving normal collection."""
    return importlib.import_module("workflow_platform.domain.bindings")


@pytest.fixture
def payload() -> dict[str, Any]:
    """Supply complete synthetic non-secret revision inputs, not product defaults."""
    return {
        "canonicalization_version": "1",
        "schema_version": 1,
        "revision_id": "00000000-0000-4000-8000-000000000001",
        "scope": "Sprawdź żółć / Prüfung",
        "parameters": {"stages": ["prepare", "agent"], "strictdoc": True},
        "correction_instructions": "",
        "template": {
            "template_id": "scoped-agent",
            "version_sha256": "1" * 64,
            "package_lock_sha256": "2" * 64,
        },
        "tool_snapshot": {
            "runtime": {
                "profile": "fixture",
                "configuration_revision": "1",
                "version": "1.0",
                "argv": ["fixture-runtime", "--structured"],
            },
            "skills": [{"id": "review", "sha256": "3" * 64}],
            "strictdoc": {"version": "0.32.1", "configuration_revision": "1"},
            "beads": {"version": "fixture-1", "configuration_revision": "1"},
        },
        "input_artifact_refs": [
            {
                "id": "00000000-0000-4000-8000-000000000010",
                "sha256": "4" * 64,
                "size_bytes": 12,
            }
        ],
        "gate_definitions": [
            {"gate_key": "schema", "definition_sha256": "5" * 64},
            {"gate_key": "tests", "definition_sha256": "6" * 64},
        ],
    }


def test_F005_UNIT_BOUNDARIES_canonical_utf8_json_and_sha256(
    bindings: ModuleType, payload: dict[str, Any]
) -> None:
    """F005-UNIT-BOUNDARIES: independently calculate exact canonical bytes/hash.

    @relation(F005-SW-008, scope=function, role=Test)
    @relation(F005-SW-012, scope=function, role=Test)
    """
    expected = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")
    binding = bindings.InputBinding.from_mapping(payload)
    assert bindings.canonical_json(payload) == expected
    assert binding.canonical_bytes == expected
    assert binding.sha256 == hashlib.sha256(expected).hexdigest()
    assert len(binding.sha256) == 64
    assert binding.sha256 == binding.sha256.lower()
    assert b"\\u" not in expected
    reordered = dict(reversed(list(payload.items())))
    reordered["template"] = dict(reversed(list(payload["template"].items())))
    assert bindings.InputBinding.from_mapping(reordered).sha256 == binding.sha256


@pytest.mark.parametrize("value", [float("nan"), float("inf"), -float("inf")])
def test_F005_UNIT_BOUNDARIES_nonfinite_numbers_are_not_evidence(
    bindings: ModuleType, payload: dict[str, Any], value: float
) -> None:
    """F005-UNIT-BOUNDARIES: non-JSON numeric values cannot acquire a binding.

    @relation(F005-SW-008, scope=function, role=Test)
    """
    payload["parameters"]["value"] = value
    with pytest.raises(ValueError):
        bindings.canonical_json(payload)
    with pytest.raises(ValueError):
        bindings.InputBinding.from_mapping(payload)


def test_F005_UNIT_BOUNDARIES_distinguish_sets_and_ordered_arrays(
    bindings: ModuleType,
) -> None:
    """F005-UNIT-BOUNDARIES: only schema-declared tags have sorted-set semantics.

    @relation(F005-SW-008, scope=function, role=Test)
    @relation(F005-SW-012, scope=function, role=Test)
    """
    first = {"tags": ["z", "a", "a"], "stages": ["prepare", "agent"]}
    second = {"tags": ["a", "z"], "stages": ["prepare", "agent"]}
    assert bindings.canonical_json(first, sorted_set_paths=("tags",)) == (
        b'{"stages":["prepare","agent"],"tags":["a","z"]}'
    )
    assert bindings.canonical_json(first, sorted_set_paths=("tags",)) == (
        bindings.canonical_json(second, sorted_set_paths=("tags",))
    )
    assert bindings.canonical_json(first) != bindings.canonical_json(second)
    second["stages"].reverse()
    assert bindings.canonical_json(first, sorted_set_paths=("tags",)) != (
        bindings.canonical_json(second, sorted_set_paths=("tags",))
    )


def test_F005_UNIT_BOUNDARIES_snapshot_resists_alias_and_assignment(
    bindings: ModuleType, payload: dict[str, Any]
) -> None:
    """F005-UNIT-BOUNDARIES: nested inputs and returned mappings are detached.

    @relation(F005-SW-012, scope=function, role=Test)
    """
    original = copy.deepcopy(payload)
    binding = bindings.InputBinding.from_mapping(payload)
    digest, encoded = binding.sha256, binding.canonical_bytes
    payload["parameters"]["stages"].append("forged")
    payload["tool_snapshot"]["skills"][0]["sha256"] = "f" * 64
    exported = binding.to_mapping()
    exported["input_artifact_refs"][0]["sha256"] = "e" * 64
    assert binding.to_mapping() == original
    assert binding.canonical_bytes == encoded
    assert binding.sha256 == digest
    with pytest.raises((AttributeError, TypeError)):
        binding.sha256 = "f" * 64


# Each path is an independently changed category; construction here means a new
# snapshot/run, not permission to mutate a pinned template in an existing run.
MUTATIONS: list[tuple[tuple[str | int, ...], Any]] = [
    (("revision_id",), "00000000-0000-4000-8000-000000000002"),
    (("scope",), "A changed scope"),
    (("parameters", "strictdoc"), False),
    (("parameters", "stages"), ["agent", "prepare"]),
    (("correction_instructions",), "Repeat with stricter evidence"),
    (("template", "template_id"), "another-registered-template"),
    (("template", "version_sha256"), "a" * 64),
    (("template", "package_lock_sha256"), "b" * 64),
    (("tool_snapshot", "runtime", "profile"), "another-declared-profile"),
    (("tool_snapshot", "runtime", "configuration_revision"), "2"),
    (("tool_snapshot", "runtime", "version"), "2.0"),
    (("tool_snapshot", "runtime", "argv"), ["fixture-runtime", "--json"]),
    (("tool_snapshot", "skills", 0, "id"), "another-skill"),
    (("tool_snapshot", "skills", 0, "sha256"), "c" * 64),
    (("tool_snapshot", "strictdoc", "version"), "0.32.2"),
    (("tool_snapshot", "strictdoc", "configuration_revision"), "2"),
    (("tool_snapshot", "beads", "version"), "fixture-2"),
    (("tool_snapshot", "beads", "configuration_revision"), "2"),
    (("input_artifact_refs", 0, "id"), "00000000-0000-4000-8000-000000000011"),
    (("input_artifact_refs", 0, "sha256"), "d" * 64),
    (("gate_definitions", 0, "definition_sha256"), "e" * 64),
    (("gate_definitions",), [
        {"gate_key": "tests", "definition_sha256": "6" * 64},
        {"gate_key": "schema", "definition_sha256": "5" * 64},
    ]),
]


def test_F005_UNIT_BOUNDARIES_artifact_set_and_ordered_gates(
    bindings: ModuleType, payload: dict[str, Any]
) -> None:
    """F005-UNIT-BOUNDARIES: ADR-006 sorts artifact refs, not gate definitions.

    @relation(F005-SW-008, scope=function, role=Test)
    @relation(F005-SW-012, scope=function, role=Test)
    """
    payload["input_artifact_refs"].append({
        "id": "00000000-0000-4000-8000-000000000009",
        "sha256": "9" * 64, "size_bytes": 3,
    })
    before = bindings.InputBinding.from_mapping(payload)
    reversed_refs = copy.deepcopy(payload)
    reversed_refs["input_artifact_refs"].reverse()
    assert bindings.InputBinding.from_mapping(reversed_refs).sha256 == before.sha256
    gate_input = bindings.build_gate_input(
        input_binding=before, artifact_refs=payload["input_artifact_refs"],
        gate_definition=payload["gate_definitions"][0],
    )
    assert bindings.build_gate_input(
        input_binding=before, artifact_refs=reversed_refs["input_artifact_refs"],
        gate_definition=payload["gate_definitions"][0],
    ).sha256 == gate_input.sha256
    reversed_refs["gate_definitions"].reverse()
    assert bindings.InputBinding.from_mapping(reversed_refs).sha256 != before.sha256


@pytest.mark.parametrize("path,value", MUTATIONS, ids=[
    ".".join(map(str, path)) for path, _ in MUTATIONS
])
def test_F005_UNIT_BOUNDARIES_binding_changes_invalidate_authority(
    bindings: ModuleType, payload: dict[str, Any],
    path: tuple[str | int, ...], value: Any,
) -> None:
    """F005-UNIT-BOUNDARIES: change each category and consume real old authority.

    @relation(F005-SW-008, scope=function, role=Test)
    @relation(F005-SW-009, scope=function, role=Test)
    @relation(F005-SW-012, scope=function, role=Test)
    @relation(F005-SW-025, scope=function, role=Test)
    """
    policy = importlib.import_module("workflow_platform.domain.policy")
    before = bindings.InputBinding.from_mapping(payload)
    changed = copy.deepcopy(payload)
    target: Any = changed
    for key in path[:-1]:
        target = target[key]
    target[path[-1]] = value
    after = bindings.InputBinding.from_mapping(changed)
    assert after.sha256 != before.sha256
    old_gate = {
        "gate_key": "tests", "input_binding_sha256": before.sha256,
        "verdict": "HUMAN_REQUIRED", "reason": "Registered manual check",
    }
    approval = {"outcome": "APPROVE", "binding_sha256": before.sha256}
    release: Callable[..., bool] = policy.can_release
    assert release(
        required_gates=[old_gate], current_gate_bindings={"tests": before.sha256},
        review_binding_sha256=before.sha256, decision=approval,
        final_review_required=True,
    ) is True
    # Fresh review without fresh gates still cannot reuse the old evaluation.
    assert release(
        required_gates=[old_gate], current_gate_bindings={"tests": after.sha256},
        review_binding_sha256=after.sha256,
        decision={"outcome": "APPROVE", "binding_sha256": after.sha256},
        final_review_required=True,
    ) is False
    fresh_gate = {**old_gate, "input_binding_sha256": after.sha256}
    # Fresh gates without fresh approval cannot reuse the old decision.
    assert release(
        required_gates=[fresh_gate], current_gate_bindings={"tests": after.sha256},
        review_binding_sha256=after.sha256, decision=approval,
        final_review_required=True,
    ) is False
    assert release(
        required_gates=[fresh_gate], current_gate_bindings={"tests": after.sha256},
        review_binding_sha256=after.sha256,
        decision={"outcome": "APPROVE", "binding_sha256": after.sha256},
        final_review_required=True,
    ) is True


@pytest.mark.parametrize("category", ["template", "gate_definitions"])
def test_F005_UNIT_BOUNDARIES_pinned_code_mutation_is_refused(
    bindings: ModuleType, payload: dict[str, Any], category: str
) -> None:
    """F005-UNIT-BOUNDARIES: new-run version changes are not in-place revisions.

    @relation(F005-SW-012, scope=function, role=Test)
    """
    binding = bindings.InputBinding.from_mapping(payload)
    changed = copy.deepcopy(payload)
    if category == "template":
        changed[category]["version_sha256"] = "f" * 64
    else:
        changed[category][0]["definition_sha256"] = "f" * 64
    assert bindings.InputBinding.from_mapping(changed).sha256 != binding.sha256
    with pytest.raises(ValueError):
        binding.revise({category: changed[category]})
    assert binding.to_mapping() == payload


@pytest.mark.parametrize("category", [
    "scope", "parameters", "input_artifact_refs", "tool_snapshot",
    "correction_instructions",
])
def test_F005_UNIT_BOUNDARIES_revision_retains_old_snapshot(
    bindings: ModuleType, payload: dict[str, Any], category: str
) -> None:
    """F005-UNIT-BOUNDARIES: correction inputs produce detached fresh bindings.

    @relation(F005-SW-012, scope=function, role=Test)
    """
    original = bindings.InputBinding.from_mapping(payload)
    changed = copy.deepcopy(payload)
    replacements: dict[str, Any] = {
        "scope": "Revised scope", "parameters": {"strictdoc": False},
        "input_artifact_refs": [], "correction_instructions": "Review again",
        "tool_snapshot": copy.deepcopy(payload["tool_snapshot"]),
    }
    replacements["tool_snapshot"]["runtime"]["configuration_revision"] = "2"
    changed[category] = replacements[category]
    revised = original.revise({category: changed[category]})
    assert revised.sha256 != original.sha256
    assert revised.to_mapping()[category] == changed[category]
    assert original.to_mapping() == payload


def test_F005_UNIT_BOUNDARIES_gate_output_only_enters_review_manifest(
    bindings: ModuleType, payload: dict[str, Any]
) -> None:
    """F005-UNIT-BOUNDARIES: output diagnostics never rewrite/hash their own input.

    @relation(F005-SW-008, scope=function, role=Test)
    @relation(F005-SW-012, scope=function, role=Test)
    """
    input_binding = bindings.InputBinding.from_mapping(payload)
    gate_input = bindings.build_gate_input(
        input_binding=input_binding, artifact_refs=payload["input_artifact_refs"],
        gate_definition=payload["gate_definitions"][0],
    )
    encoded, digest = gate_input.canonical_bytes, gate_input.sha256
    evaluation = {
        "gate_key": "schema", "input_binding_sha256": digest,
        "verdict": "PASS", "reason": "Schema validated",
        "evidence_artifact_refs": [{
            "id": "00000000-0000-4000-8000-000000000099",
            "sha256": "f" * 64, "size_bytes": 15,
        }],
    }
    review = bindings.seal_review_manifest(
        gate_inputs=[gate_input], evaluations=[evaluation],
    )
    assert gate_input.canonical_bytes == encoded
    assert gate_input.sha256 == digest == hashlib.sha256(encoded).hexdigest()
    assert b"00000000-0000-4000-8000-000000000099" not in encoded
    assert b"00000000-0000-4000-8000-000000000099" in review.canonical_bytes
    assert digest.encode("ascii") in review.canonical_bytes
    changed = copy.deepcopy(evaluation)
    changed["evidence_artifact_refs"][0]["sha256"] = "a" * 64
    next_review = bindings.seal_review_manifest(
        gate_inputs=[gate_input], evaluations=[changed],
    )
    assert next_review.sha256 != review.sha256
    assert gate_input.sha256 == digest
