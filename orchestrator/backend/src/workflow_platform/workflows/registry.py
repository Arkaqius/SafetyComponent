"""Resolve exact trusted package versions and validate detached JSON parameters."""

import json
from collections.abc import Mapping
from threading import RLock
from typing import cast

from jsonschema import Draft202012Validator  # type: ignore[import-untyped]
from jsonschema.exceptions import (  # type: ignore[import-untyped]
    SchemaError,
    ValidationError,
)
from referencing import Registry
from referencing.exceptions import Unresolvable

from workflow_platform.domain.bindings import JsonValue, canonical_json
from workflow_platform.domain.models import nonblank, sha256_value
from workflow_platform.workflows.definitions import TrustedDeclaration, WorkflowTemplate


class WorkflowRegistryError(ValueError):
    """Report registry validation without including caller inputs or code details."""

    def __init__(self, code: str, message: str) -> None:
        """Retain a stable machine code for application/transport error mapping."""
        super().__init__(message)
        self.code = code


class VersionUnavailable(WorkflowRegistryError):
    """Block continuation when its exact trusted package cannot be resolved."""

    def __init__(self) -> None:
        """Expose the approved failure code without selecting another version."""
        super().__init__(
            "VERSION_UNAVAILABLE", "The pinned workflow version is unavailable",
        )


def _check_schema(schema: Mapping[str, object]) -> None:
    if schema.get("type") != "object":
        raise ValueError("Workflow parameters require a JSON object schema")
    if schema.get("$schema", "https://json-schema.org/draft/2020-12/schema") != (
        "https://json-schema.org/draft/2020-12/schema"
    ):
        raise ValueError("Workflow schemas use JSON Schema draft 2020-12")
    Draft202012Validator.check_schema(schema)
    # Registry data is self-contained. No validation may fetch executable input
    # definitions or schemas from a caller-selected URL/file on another service.
    def check_references(value: object) -> None:
        if isinstance(value, dict):
            for key, child in value.items():
                if key in {"$ref", "$dynamicRef"} and (
                    not isinstance(child, str) or not child.startswith("#")
                ):
                    raise ValueError("Parameter schema references must be local")
                check_references(child)
        elif isinstance(value, list):
            for child in value:
                check_references(child)

    check_references(schema)


class WorkflowRegistry:
    """Publish detached trusted definitions indexed by id and exact version."""

    def __init__(self) -> None:
        """Start empty; package bootstrap explicitly registers trusted declarations."""
        self._templates: dict[tuple[str, str], WorkflowTemplate] = {}
        self._lock = RLock()

    def register(self, declaration: TrustedDeclaration) -> None:
        """Validate package metadata and refuse changed content under an existing pin.

        This entry point is for trusted application bootstrap, never UI/MCP input.
        No stage or gate function is executed during registration or validation.

        @relation(F005-SW-001, scope=function, role=Implementation)
        @relation(F005-SW-012, scope=function, role=Implementation)
        """
        try:
            template = WorkflowTemplate.from_declaration(declaration)
            _check_schema(template.parameter_schema)
        except (ValueError, TypeError, SchemaError) as error:
            raise WorkflowRegistryError(
                "INVALID_TEMPLATE", "Invalid trusted workflow declaration",
            ) from error
        key = (template.identity.template_id, template.identity.version_sha256)
        with self._lock:
            previous = self._templates.get(key)
            if previous is not None:
                if not previous.same_definition(template):
                    raise WorkflowRegistryError(
                        "TEMPLATE_VERSION_CONFLICT",
                        "Changed workflow definitions require a new version and run",
                    )
                # Identical registrations never replace the retained package.
                previous.verify_code()
                return
            self._templates[key] = template

    def resolve(self, template_id: str, version_sha256: str) -> WorkflowTemplate:
        """Return exactly the pinned package, failing closed on absence or mutation.

        @relation(F005-SW-001, scope=function, role=Implementation)
        @relation(F005-SW-012, scope=function, role=Implementation)
        """
        nonblank(template_id)
        sha256_value(version_sha256)
        with self._lock:
            template = self._templates.get((template_id, version_sha256))
            if template is None:
                raise VersionUnavailable()
            try:
                template.verify_code()
            except (ValueError, TypeError) as error:
                raise VersionUnavailable() from error
            return template

    def validate_parameters(
        self, template_id: str, version_sha256: str, parameters: Mapping[str, object],
    ) -> dict[str, JsonValue]:
        """Validate strict JSON against the selected version without coercing values.

        @relation(F005-SW-001, scope=function, role=Implementation)
        """
        template = self.resolve(template_id, version_sha256)
        try:
            detached = cast(
                dict[str, JsonValue], json.loads(canonical_json(parameters)),
            )
            validator = Draft202012Validator(
                template.parameter_schema,
                # An explicit empty registry has no retrieval callback and avoids
                # jsonschema's legacy implicit remote-reference retrieval.
                registry=Registry(),
                format_checker=Draft202012Validator.FORMAT_CHECKER,
            )
            validator.validate(detached)
        except (ValueError, TypeError, ValidationError, Unresolvable) as error:
            raise WorkflowRegistryError(
                "INVALID_PARAMETERS",
                "Parameters do not match the pinned workflow schema",
            ) from error
        return detached
