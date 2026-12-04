"""Snapshot trusted repository declarations without executing their Python code."""

import hashlib
import json
import marshal
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from types import FunctionType
from typing import Protocol, Self, cast

from workflow_platform.domain.bindings import JsonValue, canonical_json
from workflow_platform.domain.models import (
    RetryPolicy,
    TemplateIdentity,
    nonblank,
    sha256_value,
)


class TrustedDeclaration(Protocol):
    """Describe packaged input; transport payloads cannot declare executable code."""

    @property
    def identity(self) -> TemplateIdentity:
        """Return the declared code/dependency identity from the package manifest."""
        ...

    @property
    def parameter_schema(self) -> Mapping[str, object]:
        """Return the version-specific JSON Schema for submission parameters."""
        ...

    @property
    def manifest(self) -> Mapping[str, object]:
        """Return ordered stage, gate and review metadata separate from code."""
        ...

    @property
    def stage_callables(self) -> tuple[Callable[..., object], ...]:
        """Return trusted Python functions in manifest stage order."""
        ...


def _object(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or any(not isinstance(key, str) for key in value):
        raise ValueError("Expected a JSON object with string keys")
    return cast(Mapping[str, object], value)


def _objects(value: object) -> list[Mapping[str, object]]:
    if not isinstance(value, list):
        raise ValueError("Expected an ordered declaration array")
    return [_object(item) for item in value]


def _unique_keys(items: list[Mapping[str, object]], field: str) -> set[str]:
    keys = [nonblank(item.get(field)) for item in items]
    if len(set(keys)) != len(keys):
        raise ValueError(f"Duplicate {field} in workflow declaration")
    return set(keys)


def _validate_manifest(manifest: Mapping[str, object], stage_count: int) -> None:
    if (
        type(manifest.get("schema_version")) is not int
        or manifest["schema_version"] != 1
    ):
        raise ValueError("Unsupported workflow manifest schema version")
    nonblank(manifest.get("display_name"))
    stages = _objects(manifest.get("stages"))
    if not stages or len(stages) != stage_count:
        raise ValueError("Each declared stage requires one trusted Python function")
    _unique_keys(stages, "stage_key")
    _unique_keys(stages, "task_key")
    for stage in stages:
        nonblank(stage.get("adapter_kind"))
        if not isinstance(stage.get("inputs"), list) or not isinstance(
            stage.get("output_slots"), list,
        ):
            raise ValueError("Stage inputs and output slots must be arrays")
        retry = _object(stage.get("retry_policy"))
        attempts = retry.get("total_attempts")
        delay = retry.get("retry_delay_seconds")
        timeout = retry.get("timeout_seconds")
        if (
            type(attempts) is not int
            or not isinstance(delay, (int, float))
            or not isinstance(timeout, (int, float))
        ):
            raise ValueError("Stage requires finite retry and timeout settings")
        RetryPolicy(attempts, delay, timeout)
    gates = _objects(manifest.get("gate_definitions"))
    gate_keys = _unique_keys(gates, "gate_key")
    for gate in gates:
        sha256_value(gate.get("definition_sha256"))
    reviews = _objects(manifest.get("review_points"))
    _unique_keys(reviews, "review_key")
    for review in reviews:
        selected = review.get("gate_keys")
        if not isinstance(selected, list) or any(
            not isinstance(key, str) or key not in gate_keys for key in selected
        ):
            raise ValueError("Review references an undeclared gate")


def _code_identity(functions: tuple[Callable[..., object], ...]) -> tuple[str, ...]:
    digests: list[str] = []
    for function in functions:
        # The package version covers imported code and dependencies. This local
        # guard also detects changed code/defaults/closure cells after registration.
        if not isinstance(function, FunctionType):
            raise ValueError("Stages must be trusted packaged Python functions")
        captures = canonical_json({
            "module": function.__module__, "qualname": function.__qualname__,
            "defaults": list(function.__defaults__ or ()),
            "keyword_defaults": function.__kwdefaults__ or {},
            "closure": [cell.cell_contents for cell in function.__closure__ or ()],
        })
        digests.append(hashlib.sha256(
            marshal.dumps(function.__code__) + captures,
        ).hexdigest())
    return tuple(digests)


@dataclass(frozen=True, slots=True)
class WorkflowTemplate:
    """Retain immutable metadata and detect mutation of trusted function objects.

    The trusted package supplies the content digest covering workflow/gate code,
    dependency lock and selected adapter/skill versions. Packaging retains that
    exact package for active runs; this value never discovers or adopts latest.

    @relation(F005-SW-001, scope=class, role=Implementation)
    @relation(F005-SW-012, scope=class, role=Implementation)
    """

    identity: TemplateIdentity
    _parameter_schema_bytes: bytes
    _manifest_bytes: bytes
    stage_callables: tuple[Callable[..., object], ...]
    _code_digests: tuple[str, ...]

    @classmethod
    def from_declaration(cls, declaration: TrustedDeclaration) -> Self:
        """Detach a trusted structural declaration before registry publication."""
        if not isinstance(declaration.identity, TemplateIdentity):
            raise ValueError("A template requires a validated package identity")
        functions = tuple(declaration.stage_callables)
        schema = canonical_json(declaration.parameter_schema)
        manifest = canonical_json(declaration.manifest)
        _validate_manifest(_object(json.loads(manifest)), len(functions))
        return cls(declaration.identity, schema, manifest,
                   functions, _code_identity(functions))

    @property
    def parameter_schema(self) -> dict[str, JsonValue]:
        """Return a fresh JSON tree without exposing registered mutable metadata."""
        return cast(dict[str, JsonValue], json.loads(self._parameter_schema_bytes))

    @property
    def manifest(self) -> dict[str, JsonValue]:
        """Return a detached stage/gate/review manifest for persistence or display."""
        return cast(dict[str, JsonValue], json.loads(self._manifest_bytes))

    def verify_code(self) -> None:
        """Refuse a previously registered function whose bound code has changed."""
        if _code_identity(self.stage_callables) != self._code_digests:
            raise ValueError("Registered workflow code changed under its pin")

    def same_definition(self, other: Self) -> bool:
        """Compare immutable content, allowing identical package re-registration."""
        return (
            self.identity == other.identity
            and self._parameter_schema_bytes == other._parameter_schema_bytes
            and self._manifest_bytes == other._manifest_bytes
            and self._code_digests == other._code_digests
        )
