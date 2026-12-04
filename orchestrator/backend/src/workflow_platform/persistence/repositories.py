"""Provide transaction-local locking, fencing and durable replay primitives."""

from collections.abc import Mapping
from datetime import datetime
from typing import Any
from uuid import UUID

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.engine import Connection

from workflow_platform.domain.models import nonblank, sha256_value
from workflow_platform.persistence import models as m


class PersistenceConflict(RuntimeError):
    """Reject stale or missing persisted authority without leaking data."""


def _lock(connection: Connection, table: sa.Table, identity: UUID) -> dict[str, Any]:
    row = connection.execute(
        sa.select(table).where(table.c.id == identity).with_for_update()
    ).mappings().one_or_none()
    if row is None:
        raise PersistenceConflict("Required transition record is absent")
    return dict(row)


def lock_transition_rows(
    connection: Connection, *, run_id: UUID, revision_id: UUID | None = None,
    review_id: UUID | None = None, task_id: UUID | None = None,
    publication_id: UUID | None = None, expected_state: str | None = None,
    expected_version: int | None = None,
    expected_binding_sha256: str | None = None,
) -> dict[str, dict[str, Any]]:
    """Lock one lineage in run-first order, validating authority before mutation.

    Callers retain these locks until their encompassing transaction ends.

    @relation(F005-SW-011, scope=function, role=Implementation)
    """
    if not connection.in_transaction():
        raise PersistenceConflict("Transition requires an explicit transaction")
    run = _lock(connection, m.runs, run_id)
    rows = {"run": run}
    if expected_state is not None and run["state"] != expected_state:
        raise PersistenceConflict("Run state changed")
    if expected_version is not None and run["state_version"] != expected_version:
        raise PersistenceConflict("Run version changed")
    if (review_id or task_id or publication_id) and revision_id is None:
        raise PersistenceConflict("Child locks require an explicit revision")
    if revision_id is not None:
        revision = _lock(connection, m.revisions, revision_id)
        if revision["run_id"] != run_id or run["current_revision_id"] != revision_id:
            raise PersistenceConflict("Revision is no longer current")
        rows["revision"] = revision
    if review_id is not None:
        review = _lock(connection, m.reviews, review_id)
        if review["revision_id"] != revision_id:
            raise PersistenceConflict("Review belongs to another revision")
        rows["review"] = review
    if task_id is not None:
        task = _lock(connection, m.tasks, task_id)
        if task["revision_id"] != revision_id:
            raise PersistenceConflict("Task belongs to another revision")
        rows["task"] = task
    if publication_id is not None:
        publication = _lock(connection, m.artifacts, publication_id)
        if (publication["revision_id"] != revision_id
                or publication["run_id"] != run_id
                or publication["project_id"] != run["project_id"]
                or (task_id is not None and publication["task_id"] != task_id)):
            raise PersistenceConflict("Publication belongs to another lineage")
        rows["publication"] = publication
    if expected_binding_sha256 is not None:
        expected = sha256_value(expected_binding_sha256)
        owner = rows.get("review", rows.get("revision"))
        field = "binding_sha256" if "review" in rows else "input_binding_sha256"
        if owner is None or owner[field] != expected:
            raise PersistenceConflict("Evidence binding changed")
    return rows


def _task_locks(connection: Connection, task_id: UUID) -> dict[str, dict[str, Any]]:
    lineage = connection.execute(
        sa.select(m.revisions.c.run_id, m.tasks.c.revision_id)
        .join(m.tasks, m.tasks.c.revision_id == m.revisions.c.id)
        .where(m.tasks.c.id == task_id)
    ).one_or_none()
    if lineage is None:
        raise PersistenceConflict("Task is absent")
    return lock_transition_rows(
        connection, run_id=lineage.run_id, revision_id=lineage.revision_id,
        task_id=task_id,
    )


def _active(rows: dict[str, dict[str, Any]]) -> None:
    run, task = rows["run"], rows["task"]
    if (run["state"] != "RUNNING" or run["cancel_requested_at"] is not None
            or task["state"] != "RUNNING" or task["completed_result_id"] is not None):
        raise PersistenceConflict("Task is not eligible for execution")


def replace_task_lease(
    connection: Connection, *, task_id: UUID, lease_until: datetime,
) -> int:
    """Fence an expired attempt under the run/task locks; never replace live ownership.

    @relation(F005-SW-002, scope=function, role=Implementation)
    """
    rows = _task_locks(connection, task_id)
    _active(rows)
    now: datetime = connection.execute(
        sa.select(sa.func.clock_timestamp())
    ).scalar_one()
    if lease_until.tzinfo is None or lease_until <= now:
        raise PersistenceConflict("Replacement lease must end in the future")
    attempt = connection.execute(
        sa.select(m.attempts).where(m.attempts.c.task_id == task_id)
        .order_by(m.attempts.c.number.desc()).limit(1).with_for_update()
    ).mappings().one_or_none()
    if (attempt is None or attempt["state"] != "RUNNING"
            or attempt["lease_until"] > now or attempt["deadline_at"] <= now):
        raise PersistenceConflict("Attempt cannot be reclaimed")
    token = int(connection.scalar(sa.select(sa.func.max(m.attempts.c.fencing_token))
                                 .where(m.attempts.c.task_id == task_id))) + 1
    connection.execute(sa.update(m.attempts).where(m.attempts.c.id == attempt["id"])
                       .values(fencing_token=token, lease_until=lease_until))
    return token


def finalize_task_result(
    connection: Connection, *, task_id: UUID, attempt_id: UUID, result_id: UUID,
    result: Mapping[str, object], expected_fencing_token: int,
) -> UUID:
    """Commit a successful result only for the current unexpired fenced owner.

    Publication verification here checks persisted metadata, not external S3 bytes.

    @relation(F005-SW-002, scope=function, role=Implementation)
    @relation(F005-SW-006, scope=function, role=Implementation)
    """
    rows = _task_locks(connection, task_id)
    _active(rows)
    attempt = _lock(connection, m.attempts, attempt_id)
    now: datetime = connection.execute(
        sa.select(sa.func.clock_timestamp())
    ).scalar_one()
    latest = connection.scalar(sa.select(sa.func.max(m.attempts.c.fencing_token))
                               .where(m.attempts.c.task_id == task_id))
    if (type(expected_fencing_token) is not int
            or attempt["task_id"] != task_id or attempt["state"] != "RUNNING"
            or attempt["fencing_token"] != expected_fencing_token
            or latest != expected_fencing_token or attempt["lease_until"] <= now
            or attempt["deadline_at"] <= now):
        raise PersistenceConflict("Attempt ownership is obsolete or expired")
    if (result.get("id") != result_id or result.get("task_id") != task_id
            or result.get("attempt_id") != attempt_id
            or result.get("status") != "SUCCEEDED"):
        raise PersistenceConflict("Result identity does not match the owned task")
    artifact_ids = result.get("artifact_ids")
    if not isinstance(artifact_ids, list):
        raise PersistenceConflict("Result must declare artifact identities")
    for identity in sorted({UUID(str(value)) for value in artifact_ids}, key=str):
        publication = _lock(connection, m.artifacts, identity)
        if (publication["publication_state"] != "PUBLISHED"
                or publication["task_id"] != task_id
                or publication["revision_id"] != rows["revision"]["id"]
                or publication["project_id"] != rows["run"]["project_id"]):
            raise PersistenceConflict("Result references an unavailable publication")
    connection.execute(m.task_results.insert().values(**result))
    connection.execute(sa.update(m.tasks).where(m.tasks.c.id == task_id)
                       .values(state="SUCCEEDED", completed_result_id=result_id))
    connection.execute(sa.update(m.attempts).where(m.attempts.c.id == attempt_id)
                       .values(state="SUCCEEDED", finished_at=now))
    return result_id


def lookup_idempotency(
    connection: Connection, *, principal_id: UUID, operation: str, key: UUID,
    request_sha256: str,
) -> UUID | None:
    """Return the original identity only for the same principal/operation/input.

    @relation(F005-SW-011, scope=function, role=Implementation)
    """
    nonblank(operation)
    sha256_value(request_sha256)
    row = connection.execute(sa.select(m.idempotency_records).where(
        m.idempotency_records.c.principal_id == principal_id,
        m.idempotency_records.c.operation == operation,
        m.idempotency_records.c.key == key,
    )).mappings().one_or_none()
    if row is None:
        return None
    if row["request_sha256"] != request_sha256:
        raise PersistenceConflict("Idempotency key already binds different input")
    return UUID(str(row["result_reference"]))


def record_idempotency(
    connection: Connection, *, principal_id: UUID, operation: str, key: UUID,
    request_sha256: str, result_reference: UUID,
) -> None:
    """Race safely to one immutable response identity in the caller's transaction.

    @relation(F005-SW-011, scope=function, role=Implementation)
    """
    nonblank(operation)
    sha256_value(request_sha256)
    connection.execute(insert(m.idempotency_records).values(
        principal_id=principal_id, operation=operation, key=key,
        request_sha256=request_sha256, result_reference=result_reference,
        created_at=sa.func.clock_timestamp(),
    ).on_conflict_do_nothing())
    recorded = lookup_idempotency(
        connection, principal_id=principal_id, operation=operation, key=key,
        request_sha256=request_sha256,
    )
    if recorded != result_reference:
        raise PersistenceConflict("Idempotent response identity already recorded")
