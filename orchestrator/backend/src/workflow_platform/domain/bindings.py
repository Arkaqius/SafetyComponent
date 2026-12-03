"""Freeze canonical revision inputs separately from gate and final review evidence."""

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Self, cast
from uuid import UUID

from workflow_platform.domain.models import (
    ArtifactReference,
    GateResult,
    Sha256,
    TemplateIdentity,
    nonblank,
    sha256_value,
)

type JsonValue = (
    None | bool | int | float | str | list[JsonValue] | dict[str, JsonValue]
)


def _json_value(value: object, sets: frozenset[str], path: str = "") -> JsonValue:
    if isinstance(value, Mapping):
        result: dict[str, JsonValue] = {}
        for key, item in value.items():
            if not isinstance(key, str):
                raise ValueError("JSON object keys must be strings")
            child_path = f"{path}.{key}" if path else key
            result[key] = _json_value(item, sets, child_path)
        return result
    if isinstance(value, list):
        items = [_json_value(item, sets, f"{path}.{index}")
                 for index, item in enumerate(value)]
        if path in sets:
            unique = {_encode(item): item for item in items}
            return [unique[key] for key in sorted(unique)]
        return items
    if value is None or type(value) in (str, bool, int, float):
        return cast(JsonValue, value)
    raise ValueError("Evidence must contain only JSON values")


def _encode(value: JsonValue) -> bytes:
    return json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8")


def canonical_json(
    mapping: Mapping[str, object], *, sorted_set_paths: Sequence[str] = (),
) -> bytes:
    """Encode strict JSON, preserving arrays except explicit dotted set paths.

    Numeric values retain their JSON integer/float representation. UUIDs and
    digests must already be schema-defined strings, never coerced with repr().

    @relation(F005-SW-008, scope=function, role=Implementation)
    @relation(F005-SW-012, scope=function, role=Implementation)
    """
    if not isinstance(mapping, Mapping):
        raise ValueError("A binding must be a JSON object")
    return _encode(_json_value(mapping, frozenset(sorted_set_paths)))


def _object(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or any(not isinstance(k, str) for k in value):
        raise ValueError("Expected an object with string keys")
    return cast(Mapping[str, object], value)


def _artifact_refs(value: object) -> list[dict[str, JsonValue]]:
    if not isinstance(value, list):
        raise ValueError("Expected an artifact reference array")
    refs: dict[str, dict[str, JsonValue]] = {}
    for item in value:
        ref = ArtifactReference.from_mapping(_object(item))
        identity = str(ref.id)
        encoded: dict[str, JsonValue] = {
            "id": identity, "sha256": ref.sha256, "size_bytes": ref.size_bytes,
        }
        if identity in refs and refs[identity] != encoded:
            raise ValueError("Conflicting metadata for the same artifact identity")
        refs[identity] = encoded
    return [refs[key] for key in sorted(refs)]


def _gate_definition(value: object) -> Mapping[str, object]:
    definition = _object(value)
    nonblank(definition.get("gate_key"))
    sha256_value(definition.get("definition_sha256"))
    return definition


@dataclass(frozen=True, slots=True)
class EvidenceManifest:
    """Store only immutable bytes, exporting detached mappings on demand.

    @relation(F005-SW-008, scope=class, role=Implementation)
    @relation(F005-SW-012, scope=class, role=Implementation)
    """

    canonical_bytes: bytes

    def __post_init__(self) -> None:
        """Require strict canonical versioned JSON even for direct construction."""
        if not isinstance(self.canonical_bytes, bytes):
            raise ValueError("Manifest storage must be immutable bytes")
        value = self.to_mapping()
        if value.get("canonicalization_version") != "1":
            raise ValueError("Unsupported canonicalization version")
        if canonical_json(value) != self.canonical_bytes:
            raise ValueError("Manifest bytes are not canonical JSON")

    @property
    def sha256(self) -> Sha256:
        """Return the content identity of this immutable manifest."""
        return Sha256(hashlib.sha256(self.canonical_bytes).hexdigest())

    def to_mapping(self) -> dict[str, JsonValue]:
        """Decode an independent tree; callers cannot mutate stored evidence."""
        value: object = json.loads(self.canonical_bytes)
        return cast(dict[str, JsonValue], dict(_object(value)))


@dataclass(frozen=True, slots=True)
class InputBinding(EvidenceManifest):
    """Retain an immutable revision and pinned template/gate identity.

    @relation(F005-SW-001, scope=class, role=Implementation)
    @relation(F005-SW-012, scope=class, role=Implementation)
    """

    def __post_init__(self) -> None:
        """Validate the revision envelope without performing registry or storage I/O."""
        EvidenceManifest.__post_init__(self)
        value = self.to_mapping()
        if type(value.get("schema_version")) is not int or value["schema_version"] != 1:
            raise ValueError("Unsupported revision schema version")
        revision_id = value.get("revision_id")
        if not isinstance(revision_id, str) or str(UUID(revision_id)) != revision_id:
            raise ValueError("Expected a canonical UUID revision identity")
        nonblank(value.get("scope"))
        _object(value.get("parameters"))
        _object(value.get("tool_snapshot"))
        if not isinstance(value.get("correction_instructions"), str):
            raise ValueError("Correction instructions must be text")
        template = _object(value.get("template"))
        TemplateIdentity(
            nonblank(template.get("template_id")),
            sha256_value(template.get("version_sha256")),
            sha256_value(template.get("package_lock_sha256")),
        )
        definitions = value.get("gate_definitions")
        if not isinstance(definitions, list):
            raise ValueError("Expected ordered gate definitions")
        keys = [nonblank(_gate_definition(d).get("gate_key")) for d in definitions]
        if len(set(keys)) != len(keys):
            raise ValueError("Gate keys must be unique")
        canonical_refs = _artifact_refs(value.get("input_artifact_refs"))
        if canonical_refs != value["input_artifact_refs"]:
            raise ValueError("Artifact references must be a canonical sorted set")

    @classmethod
    def from_mapping(cls, mapping: Mapping[str, object]) -> Self:
        """Detach input values and normalize schema-declared artifact identity sets."""
        detached = dict(_object(_json_value(mapping, frozenset())))
        detached["input_artifact_refs"] = _artifact_refs(
            detached.get("input_artifact_refs")
        )
        return cls(canonical_json(detached))

    def revise(self, changes: Mapping[str, object]) -> Self:
        """Create a fresh snapshot, refusing in-place code or schema migration.

        Template schema/profile allowlisting and new revision identity allocation
        belong to the revision service. This value operation changes no run pointer.

        @relation(F005-SW-012, scope=function, role=Implementation)
        """
        previous = self.to_mapping()
        supported = {
            "revision_id", "scope", "parameters", "input_artifact_refs",
            "tool_snapshot", "correction_instructions",
        }
        for key, value in changes.items():
            if key in {"template", "gate_definitions"} and value == previous.get(key):
                continue
            if key not in supported:
                raise ValueError("Pinned code/schema changes require a new run")
        return self.from_mapping({**previous, **changes})


def build_gate_input(
    input_binding: InputBinding,
    artifact_refs: list[Mapping[str, object]],
    gate_definition: Mapping[str, object],
) -> EvidenceManifest:
    """Bind only inputs available before gate execution, never its future output.

    @relation(F005-SW-008, scope=function, role=Implementation)
    """
    revision = input_binding.to_mapping()
    definition = _gate_definition(gate_definition)
    if definition not in cast(list[JsonValue], revision["gate_definitions"]):
        raise ValueError("Gate definition does not match the pinned revision")
    references = _artifact_refs(artifact_refs)
    original_refs = {
        ref["id"]: ref for ref in _artifact_refs(revision["input_artifact_refs"])
    }
    for ref in references:
        identity = ref["id"]
        if identity in original_refs and ref != original_refs[identity]:
            raise ValueError("Artifact identity conflicts with the pinned input")
    return EvidenceManifest(canonical_json({
        "canonicalization_version": "1", "schema_version": 1,
        "kind": "gate_input", "input_binding": revision,
        "input_binding_sha256": input_binding.sha256,
        "artifact_refs": references,
        "gate_definition": definition,
    }))


def seal_review_manifest(
    gate_inputs: Sequence[EvidenceManifest],
    evaluations: Sequence[Mapping[str, object]],
) -> EvidenceManifest:
    """Seal completed gate results and diagnostics without rewriting gate inputs.

    Storage must verify publication/project ownership before calling this function.

    @relation(F005-SW-008, scope=function, role=Implementation)
    @relation(F005-SW-012, scope=function, role=Implementation)
    """
    expected: dict[str, Sha256] = {}
    bindings: set[object] = set()
    for gate_input in gate_inputs:
        value = gate_input.to_mapping()
        if value.get("kind") != "gate_input":
            raise ValueError("Expected gate-input manifests")
        key = nonblank(_gate_definition(value.get("gate_definition")).get("gate_key"))
        if key in expected:
            raise ValueError("Duplicate gate inputs")
        expected[key] = gate_input.sha256
        bindings.add(sha256_value(value.get("input_binding_sha256")))
    if not expected or len(bindings) != 1:
        raise ValueError("Review requires gates from one revision binding")
    sealed: list[Mapping[str, object]] = []
    seen: set[str] = set()
    for evaluation in evaluations:
        result = GateResult.from_mapping(evaluation)
        if result.gate_key in seen or expected.get(result.gate_key) != (
            result.input_binding_sha256
        ):
            raise ValueError("Stale, duplicate or unregistered gate evaluation")
        detached = dict(evaluation)
        detached["evidence_artifact_refs"] = _artifact_refs(
            evaluation.get("evidence_artifact_refs")
        )
        sealed.append(detached)
        seen.add(result.gate_key)
    if seen != set(expected):
        raise ValueError("Incomplete gate evaluations")
    return EvidenceManifest(canonical_json({
        "canonicalization_version": "1", "schema_version": 1,
        "kind": "review_manifest",
        "gate_inputs": [{"sha256": item.sha256, "manifest": item.to_mapping()}
                        for item in gate_inputs],
        "evaluations": sealed,
    }))
