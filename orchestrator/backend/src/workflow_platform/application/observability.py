"""Read durable workflow history and append bounded, redacted diagnostic logs."""

from __future__ import annotations

import base64
import json
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.engine import Engine

from workflow_platform.persistence import models as m
from workflow_platform.persistence.repositories import PersistenceConflict


class ObservabilityService:
    """Project persisted application state without retaining client sessions.

    @relation(F005-SW-002, scope=class, role=Implementation)
    @relation(F005-SW-003, scope=class, role=Implementation)
    @relation(F005-SW-014, scope=class, role=Implementation)
    """

    def __init__(self, *, engine: Engine, secret_values: tuple[str, ...] = ()) -> None:
        """Receive the application database and installation-owned redaction values."""
        self.engine = engine
        self._secrets = tuple(sorted({s for s in secret_values if s}, key=len,
                                     reverse=True))

    def _safe(self, value: Any) -> Any:
        if isinstance(value, str):
            for secret in self._secrets:
                value = value.replace(secret, "[REDACTED]")
            if "Traceback (most recent call last)" in value:
                value = "Diagnostic details omitted; inspect restricted service logs"
            return value
        if isinstance(value, UUID):
            return str(value)
        if isinstance(value, datetime):
            return value.isoformat()
        if isinstance(value, dict):
            return {self._safe(key): self._safe(child) for key, child in value.items()}
        if isinstance(value, (tuple, list)):
            return [self._safe(child) for child in value]
        return value

    def append_log(
        self, *, run_id: UUID, task_id: UUID | None, attempt_id: UUID | None,
        stream: str, message: str, timestamp: datetime,
    ) -> dict[str, Any]:
        """Allocate a per-run append sequence under the same lock as process logs."""
        if (not isinstance(message, str) or not isinstance(stream, str)
                or not stream.strip() or timestamp.tzinfo is None):
            raise ValueError("Logs require text, stream and an aware timestamp")
        with self.engine.begin() as connection:
            run: UUID | None = connection.execute(sa.select(m.runs.c.id).where(
                m.runs.c.id == run_id).with_for_update()).scalar_one_or_none()
            if run is None:
                raise PersistenceConflict("Run is absent")
            if task_id is not None:
                owner: Any = connection.execute(sa.select(m.revisions.c.run_id).join(
                    m.tasks, m.tasks.c.revision_id == m.revisions.c.id,
                ).where(m.tasks.c.id == task_id)).scalar_one_or_none()
                if owner != run_id:
                    raise PersistenceConflict("Log task belongs to another run")
            if attempt_id is not None:
                owner = connection.execute(sa.select(m.attempts.c.task_id).where(
                    m.attempts.c.id == attempt_id)).scalar_one_or_none()
                if task_id is None or owner != task_id:
                    raise PersistenceConflict("Log attempt belongs to another task")
            sequence = int(connection.scalar(sa.select(sa.func.max(
                m.log_entries.c.sequence)).where(
                    m.log_entries.c.run_id == run_id)) or 0)
            row = dict(id=uuid4(), run_id=run_id, task_id=task_id,
                       attempt_id=attempt_id, sequence=sequence + 1,
                       timestamp=timestamp, stream=self._safe(stream),
                       message=self._safe(message))
            connection.execute(m.log_entries.insert().values(row))
        return dict(self._safe(row))

    def logs(
        self, *, run_id: UUID, after_cursor: str | None = None,
        limit: int = 50, task_id: UUID | None = None,
    ) -> dict[str, Any]:
        """Return an exact append boundary scoped to the run and selected task."""
        if type(limit) is not int or not 1 <= limit <= 200:
            raise ValueError("Log page limit must be between 1 and 200")
        sequence = 0
        if after_cursor is not None:
            try:
                if len(after_cursor) > 1024:
                    raise ValueError
                cursor = json.loads(base64.b64decode(after_cursor, altchars=b"-_",
                                                    validate=True))
                if (set(cursor) != {"v", "run", "task", "sequence"}
                        or cursor["v"] != 1 or cursor["run"] != str(run_id)
                        or cursor["task"] != (str(task_id) if task_id else None)
                        or type(cursor["sequence"]) is not int
                        or cursor["sequence"] < 0):
                    raise ValueError
                sequence = cursor["sequence"]
            except (ValueError, TypeError, KeyError):
                raise ValueError(
                    "Invalid log cursor for the selected run and task") from None
        query = sa.select(m.log_entries).where(
            m.log_entries.c.run_id == run_id, m.log_entries.c.sequence > sequence)
        if task_id is not None:
            query = query.where(m.log_entries.c.task_id == task_id)
        with self.engine.connect() as connection:
            records = [dict(row) for row in connection.execute(query.order_by(
                m.log_entries.c.sequence).limit(limit)).mappings()]
        boundary = records[-1]["sequence"] if records else sequence
        encoded = base64.urlsafe_b64encode(json.dumps({
            "v": 1, "run": str(run_id), "task": str(task_id) if task_id else None,
            "sequence": boundary,
        }, separators=(",", ":")).encode()).decode()
        return {"records": self._safe(records), "next_cursor": encoded}

    def get_run(self, *, run_id: UUID) -> dict[str, Any]:
        """Restore status, chronology, review and diagnostics from one DB snapshot."""
        with self.engine.connect().execution_options(
            isolation_level="REPEATABLE READ",
        ) as connection, connection.begin():
            run = connection.execute(sa.select(m.runs).where(
                m.runs.c.id == run_id)).mappings().one_or_none()
            if run is None:
                raise PersistenceConflict("Run is absent")
            revisions = [dict(row) for row in connection.execute(sa.select(
                m.revisions).where(m.revisions.c.run_id == run_id).order_by(
                    m.revisions.c.sequence)).mappings()]
            revision_ids = [row["id"] for row in revisions]
            tasks = [dict(row) for row in connection.execute(sa.select(m.tasks).where(
                m.tasks.c.revision_id.in_(revision_ids)).order_by(
                    m.tasks.c.stage_key, m.tasks.c.task_key)).mappings()]
            attempts = [dict(row) for row in connection.execute(sa.select(
                m.attempts).where(m.attempts.c.task_id.in_([t["id"] for t in tasks]))
                .order_by(m.attempts.c.task_id, m.attempts.c.number)).mappings()]
            segments = [dict(row) for row in connection.execute(sa.select(
                m.segments).where(m.segments.c.run_id == run_id).order_by(
                    m.segments.c.transition_key)).mappings()]
            gates = [dict(row) for row in connection.execute(sa.select(
                m.gate_evaluations).where(m.gate_evaluations.c.revision_id.in_(
                    revision_ids))).mappings()]
            reviews = [dict(row) for row in connection.execute(sa.select(
                m.reviews).where(m.reviews.c.revision_id.in_(revision_ids))).mappings()]
            diagnostics: list[UUID] = list(connection.execute(sa.select(
                m.log_entries.c.id).where(
                m.log_entries.c.run_id == run_id).order_by(
                    m.log_entries.c.sequence)).scalars())
        stages = []
        priority = ["FAILED", "CANCELLED", "RUNNING", "RETRY_WAIT",
                    "PENDING", "SUCCEEDED"]
        for revision in revisions:
            keys = sorted({t["stage_key"] for t in tasks
                           if t["revision_id"] == revision["id"]})
            for key in keys:
                states = {t["state"] for t in tasks
                          if t["revision_id"] == revision["id"]
                          and t["stage_key"] == key}
                stages.append({"revision_id": revision["id"], "stage_key": key,
                               "state": next(s for s in priority if s in states)})
        for task in tasks:
            task["task_id"] = task["id"]
        for attempt in attempts:
            attempt["attempt_id"] = attempt["id"]
        pending = next((r for r in reviews if r["state"] == "pending"
                        and r["revision_id"] == run["current_revision_id"]), None)
        snapshot = {**dict(run), "run_id": run_id, "revisions": revisions,
                    "segments": segments, "stages": stages, "tasks": tasks,
                    "attempts": attempts, "gate_verdicts": gates,
                    "pending_review": pending, "diagnostic_refs": diagnostics}
        return dict(self._safe(snapshot))
