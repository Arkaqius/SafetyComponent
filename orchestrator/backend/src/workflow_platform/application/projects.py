"""Create and query persisted project groups with stable cursor pagination."""

import base64
import hashlib
import json
from collections.abc import Mapping
from datetime import UTC, datetime
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from workflow_platform.domain.bindings import canonical_json
from workflow_platform.domain.models import nonblank
from workflow_platform.persistence import models as m
from workflow_platform.persistence.repositories import (
    PersistenceConflict,
    lookup_idempotency,
    record_idempotency,
)
from workflow_platform.persistence.session import transaction


class ApplicationError(ValueError):
    """Report a stable application failure code without echoing private inputs."""

    def __init__(self, code: str, message: str) -> None:
        """Retain the public error category for transport adapters."""
        super().__init__(message)
        self.code = code


def _uuid(value: object) -> UUID:
    if isinstance(value, UUID):
        return value
    if not isinstance(value, str):
        raise ApplicationError("INVALID_INPUT", "A UUID identity is required")
    try:
        return UUID(value)
    except ValueError:
        raise ApplicationError("INVALID_INPUT", "A UUID identity is required") from None


def _wire(value: Any) -> Any:
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.astimezone(UTC).isoformat()
    if isinstance(value, Mapping):
        return {key: _wire(child) for key, child in value.items()}
    if isinstance(value, (tuple, list)):
        return [_wire(child) for child in value]
    return value


def _request_identity(
    connection: Connection, operation: str, principal_id: UUID | None,
    key: UUID | None, fingerprint: str,
) -> UUID | None:
    if principal_id is None and key is None:
        return None
    if principal_id is None or key is None:
        raise ApplicationError(
            "INVALID_INPUT", "Idempotency requires principal and key",
        )
    principal_id, key = _uuid(principal_id), _uuid(key)
    # Serialize identical submissions before creating business rows. A hash collision
    # only serializes unrelated requests; persisted composite uniqueness is authority.
    lock = hashlib.sha256(canonical_json({
        "principal_id": str(principal_id), "operation": operation, "key": str(key),
    })).digest()[:8]
    connection.execute(sa.select(sa.func.pg_advisory_xact_lock(
        int.from_bytes(lock, "big", signed=True),
    )))
    try:
        return lookup_idempotency(
            connection, principal_id=principal_id, operation=operation, key=key,
            request_sha256=fingerprint,
        )
    except PersistenceConflict:
        raise ApplicationError(
            "IDEMPOTENCY_CONFLICT", "Idempotency key already binds different input",
        ) from None


def _record_request(
    connection: Connection, operation: str, principal_id: UUID | None,
    key: UUID | None, fingerprint: str, identity: UUID,
) -> None:
    if principal_id is not None and key is not None:
        record_idempotency(
            connection, principal_id=_uuid(principal_id), operation=operation,
            key=_uuid(key), request_sha256=fingerprint, result_reference=identity,
        )


def _page(
    connection: Connection, statement: sa.Select[Any], table: sa.Table,
    *, limit: int, cursor: str | None, context: Mapping[str, object],
) -> dict[str, Any]:
    if type(limit) is not int or not 1 <= limit <= 200:
        raise ApplicationError("INVALID_INPUT", "Page limit must be between 1 and 200")
    context_hash = hashlib.sha256(canonical_json(context)).hexdigest()
    if cursor is not None:
        try:
            encoded = base64.b64decode(cursor, altchars=b"-_", validate=True)
            values = json.loads(encoded)
            if not isinstance(values, dict) or set(values) != {"at", "id", "context"}:
                raise ValueError
            if values["context"] != context_hash:
                raise ValueError
            at = datetime.fromisoformat(values["at"])
            if at.tzinfo is None:
                raise ValueError
            identity = _uuid(values["id"])
        except (ValueError, TypeError, KeyError):
            raise ApplicationError(
                "INVALID_INPUT", "Invalid pagination cursor",
            ) from None
        statement = statement.where(sa.tuple_(table.c.created_at, table.c.id) > (
            at, identity,
        ))
    rows = connection.execute(statement.order_by(
        table.c.created_at, table.c.id,
    ).limit(limit + 1)).mappings().all()
    next_cursor = None
    if len(rows) > limit:
        last = rows[limit - 1]
        next_cursor = base64.urlsafe_b64encode(canonical_json({
            "at": last["created_at"].isoformat(), "id": str(last["id"]),
            "context": context_hash,
        })).decode("ascii")
    return {"items": [_wire(row) for row in rows[:limit]], "next_cursor": next_cursor}


class ProjectService:
    """Own project creation and read-only grouping queries; perform no dispatch."""

    def __init__(self, engine: Engine) -> None:
        """Use the explicitly configured application database."""
        self._engine = engine

    def create(
        self, name: str, *, principal_id: UUID | None = None,
        idempotency_key: UUID | None = None,
    ) -> dict[str, Any]:
        """Commit a nonblank named project and optional replay identity together.

        @relation(F005-SW-001, scope=function, role=Implementation)
        """
        nonblank(name)
        fingerprint = hashlib.sha256(canonical_json({"name": name})).hexdigest()
        with transaction(self._engine) as connection:
            identity = _request_identity(
                connection, "create_project", principal_id, idempotency_key,
                fingerprint,
            )
            if identity is None:
                identity = uuid4()
                connection.execute(m.projects.insert().values(
                    id=identity, name=name, created_at=datetime.now(UTC),
                ))
                _record_request(connection, "create_project", principal_id,
                                idempotency_key, fingerprint, identity)
            row = connection.execute(sa.select(m.projects).where(
                m.projects.c.id == identity,
            )).mappings().one()
            result: dict[str, Any] = _wire(row)
        return result

    def get(self, project_id: UUID | str) -> dict[str, Any]:
        """Return the persisted identity or a stable missing-resource failure."""
        with self._engine.connect() as connection:
            row = connection.execute(sa.select(m.projects).where(
                m.projects.c.id == _uuid(project_id),
            )).mappings().one_or_none()
            if row is None:
                raise ApplicationError("NOT_FOUND", "Project is absent")
            result: dict[str, Any] = _wire(row)
            return result

    def list(self, *, cursor: str | None = None, limit: int = 50) -> dict[str, Any]:
        """List persisted projects in stable created-at/identity order."""
        with self._engine.connect() as connection:
            return _page(connection, sa.select(m.projects), m.projects,
                         limit=limit, cursor=cursor, context={"operation": "projects"})
