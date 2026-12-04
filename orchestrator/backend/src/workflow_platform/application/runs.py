"""Accept exact registered inputs durably before any workflow dispatch."""

import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any, Protocol, cast
from uuid import UUID, uuid4, uuid5

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection, Engine

from workflow_platform.application.projects import (
    ApplicationError,
    _page,
    _record_request,
    _request_identity,
    _uuid,
    _wire,
)
from workflow_platform.domain.bindings import InputBinding, JsonValue, canonical_json
from workflow_platform.domain.models import ArtifactReference, RunState, nonblank
from workflow_platform.persistence import models as m
from workflow_platform.persistence.session import transaction
from workflow_platform.workflows.definitions import WorkflowTemplate
from workflow_platform.workflows.registry import WorkflowRegistry


class ArtifactQuery(Protocol):
    """Query published catalog metadata for application ownership validation."""

    def lookup(self, identity: UUID) -> Mapping[str, object] | None:
        """Return catalog metadata or explicit absence for an artifact identity."""
        ...


def _object(value: object) -> Mapping[str, object]:
    if not isinstance(value, Mapping) or any(not isinstance(key, str) for key in value):
        raise ApplicationError("INVALID_INPUT", "Expected a JSON object")
    return cast(Mapping[str, object], value)


def _references(value: object) -> list[dict[str, JsonValue]]:
    if not isinstance(value, list):
        raise ApplicationError("INVALID_INPUT", "Expected artifact reference array")
    references: dict[str, dict[str, JsonValue]] = {}
    for item in value:
        ref = ArtifactReference.from_mapping(_object(item))
        identity = str(ref.id)
        candidate: dict[str, JsonValue] = {
            "id": identity, "sha256": ref.sha256, "size_bytes": ref.size_bytes,
        }
        if identity in references and candidate != references[identity]:
            raise ApplicationError("INVALID_INPUT", "Conflicting artifact references")
        references[identity] = candidate
    return [references[key] for key in sorted(references)]


def _acceptance(connection: Connection, run_id: UUID) -> dict[str, Any]:
    # The initial acceptance response is immutable even if the run has since advanced.
    revision = connection.execute(sa.select(m.revisions).where(
        m.revisions.c.run_id == run_id, m.revisions.c.sequence == 1,
    )).mappings().one()
    return {
        "run_id": str(run_id), "revision_id": str(revision["id"]),
        "state": "QUEUED", "state_version": 1,
        "input_binding_sha256": revision["input_binding_sha256"],
    }


class RunService:
    """Create immutable run revisions and query authoritative application records."""

    def __init__(
        self, engine: Engine, registry: WorkflowRegistry, artifact_query: ArtifactQuery,
        tool_snapshot: Mapping[str, object],
    ) -> None:
        """Freeze explicitly supplied non-secret tool configuration for this service."""
        self._engine = engine
        self._registry = registry
        self._artifacts = artifact_query
        self._tool_bytes = canonical_json(tool_snapshot)

    def _catalog(self, project_id: UUID, refs: list[dict[str, JsonValue]]) -> None:
        for ref in refs:
            identity = _uuid(ref["id"])
            record = self._artifacts.lookup(identity)
            if (record is None or _uuid(record.get("id")) != identity
                    or _uuid(record.get("project_id")) != project_id
                    or record.get("publication_state") != "PUBLISHED"
                    or record.get("sha256") != ref["sha256"]
                    or type(record.get("size_bytes")) is not int
                    or record["size_bytes"] != ref["size_bytes"]):
                raise ApplicationError("INVALID_INPUT", "Input artifact is unavailable")

    @staticmethod
    def _template(connection: Connection, template: WorkflowTemplate) -> None:
        manifest = template.manifest
        manifest["package_lock_sha256"] = template.identity.package_lock_sha256
        values = {
            "template_id": template.identity.template_id,
            "version_sha256": template.identity.version_sha256,
            "schema_version": manifest["schema_version"],
            "display_name": manifest["display_name"],
            "parameter_schema": template.parameter_schema, "manifest": manifest,
        }
        connection.execute(insert(m.template_versions).values(**values)
                           .on_conflict_do_nothing())
        existing = connection.execute(sa.select(m.template_versions).where(
            m.template_versions.c.template_id == template.identity.template_id,
            m.template_versions.c.version_sha256 == template.identity.version_sha256,
        )).mappings().one()
        if dict(existing) != values:
            raise ApplicationError(
                "TEMPLATE_VERSION_CONFLICT", "Stored template disagrees with its pin",
            )

    def submit(
        self, command: Mapping[str, object], *, principal_id: UUID | None = None,
        idempotency_key: UUID | None = None,
    ) -> dict[str, Any]:
        """Validate exact inputs and commit run, revision and outbox atomically.

        Trusted transport supplies authenticated principal/idempotency metadata
        separately from the actor-free command. No callable or dispatcher is invoked.

        @relation(F005-SW-001, scope=function, role=Implementation)
        """
        fields = {"project_id", "template_id", "template_version", "scope",
                  "parameters", "input_artifact_refs"}
        if set(_object(command)) != fields:
            raise ApplicationError("INVALID_INPUT", "Unexpected or missing run fields")
        detached = _object(json.loads(canonical_json(command)))
        project_id = _uuid(detached["project_id"])
        template_id = nonblank(detached["template_id"])
        version = nonblank(detached["template_version"])
        scope = nonblank(detached["scope"])
        parameters = _object(detached["parameters"])
        refs = _references(detached["input_artifact_refs"])
        normalized = {**detached, "project_id": str(project_id),
                      "input_artifact_refs": refs}
        fingerprint = hashlib.sha256(canonical_json(normalized)).hexdigest()
        with transaction(self._engine) as connection:
            replay = _request_identity(
                connection, "start_workflow", principal_id, idempotency_key,
                fingerprint,
            )
            if replay is not None:
                result = _acceptance(connection, replay)
            else:
                if connection.scalar(sa.select(m.projects.c.id).where(
                    m.projects.c.id == project_id,
                )) is None:
                    raise ApplicationError("NOT_FOUND", "Project is absent")
                template = self._registry.resolve(template_id, version)
                validated = self._registry.validate_parameters(
                    template_id, version, parameters,
                )
                self._catalog(project_id, refs)
                run_id, revision_id = uuid4(), uuid4()
                now = datetime.now(UTC)
                tools = _object(json.loads(self._tool_bytes))
                binding = InputBinding.from_mapping({
                    "canonicalization_version": "1", "schema_version": 1,
                    "revision_id": str(revision_id), "scope": scope,
                    "parameters": validated, "correction_instructions": "",
                    "template": {
                        "template_id": template_id, "version_sha256": version,
                        "package_lock_sha256": template.identity.package_lock_sha256,
                    },
                    "tool_snapshot": tools, "input_artifact_refs": refs,
                    "gate_definitions": template.manifest["gate_definitions"],
                })
                self._template(connection, template)
                connection.execute(m.runs.insert().values(
                    id=run_id, project_id=project_id, template_id=template_id,
                    template_version=version, state="QUEUED", state_version=1,
                    current_revision_id=None, cancel_requested_at=None, created_at=now,
                ))
                connection.execute(m.revisions.insert().values(
                    id=revision_id, run_id=run_id, sequence=1, parent_revision_id=None,
                    correction_decision_id=None, correction_instructions="",
                    scope=scope, parameters=validated, input_artifact_refs=refs,
                    input_binding_sha256=binding.sha256, tool_snapshot=tools,
                    created_at=now,
                ))
                connection.execute(sa.update(m.runs).where(m.runs.c.id == run_id)
                                   .values(current_revision_id=revision_id))
                transition = uuid5(run_id, f"initial-work:{revision_id}")
                connection.execute(m.outbox_events.insert().values(
                    id=transition, transition_key=str(transition), kind="work",
                    payload_version=1, state="pending", lease_until=None,
                    retry_at=None, delivery_reference=None, payload={
                        "transition_key": str(transition), "run_id": str(run_id),
                        "revision_id": str(revision_id), "segment_kind": "work",
                        "template_id": template_id, "template_version": version,
                    },
                ))
                _record_request(connection, "start_workflow", principal_id,
                                idempotency_key, fingerprint, run_id)
                result = _acceptance(connection, run_id)
        return result

    def list(
        self, *, project_id: UUID | str | None = None, state: str | None = None,
        cursor: str | None = None, limit: int = 50,
    ) -> dict[str, Any]:
        """Read a stable cursor page of matching application run states."""
        statement = sa.select(m.runs)
        project = None if project_id is None else _uuid(project_id)
        if project is not None:
            statement = statement.where(m.runs.c.project_id == project)
        if state is not None:
            statement = statement.where(m.runs.c.state == RunState(state).value)
        with self._engine.connect() as connection:
            return _page(connection, statement, m.runs, limit=limit, cursor=cursor,
                         context={"operation": "runs", "project_id": _wire(project),
                                  "state": state})

    def get(self, run_id: UUID | str) -> dict[str, Any]:
        """Read consistent persisted detail without consulting Prefect or stages."""
        # A read-only repeatable snapshot keeps revisions and progress correlated.
        with self._engine.connect().execution_options(
            isolation_level="REPEATABLE READ",
        ) as connection, connection.begin():
            identity = _uuid(run_id)
            row = connection.execute(sa.select(m.runs).where(
                m.runs.c.id == identity,
            )).mappings().one_or_none()
            if row is None:
                raise ApplicationError("NOT_FOUND", "Run is absent")
            result: dict[str, Any] = _wire(row)
            revisions = connection.execute(sa.select(m.revisions).where(
                m.revisions.c.run_id == identity,
            ).order_by(m.revisions.c.sequence)).mappings().all()
            revision_ids = [revision["id"] for revision in revisions]
            result["revisions"] = _wire(revisions)
            result["revision"] = next((
                _wire(revision) for revision in revisions
                if revision["id"] == row["current_revision_id"]
            ), None)
            for name in ("segments", "tasks", "gate_evaluations", "reviews"):
                table = getattr(m, name)
                result[name] = _wire(connection.execute(sa.select(table).where(
                    table.c.revision_id.in_(revision_ids),
                ).order_by(table.c.id)).mappings().all())
            task_ids = [task["id"] for task in result["tasks"]]
            result["attempts"] = _wire(connection.execute(sa.select(m.attempts).where(
                m.attempts.c.task_id.in_([_uuid(value) for value in task_ids]),
            ).order_by(m.attempts.c.task_id, m.attempts.c.number)).mappings().all())
            result["task_results"] = _wire(connection.execute(
                sa.select(m.task_results).where(m.task_results.c.task_id.in_(
                    [_uuid(value) for value in task_ids],
                )).order_by(m.task_results.c.id),
            ).mappings().all())
            result["pending_reviews"] = [
                review for review in result["reviews"] if review["state"] == "pending"
                and review["revision_id"] == str(row["current_revision_id"])
            ]
            return result
