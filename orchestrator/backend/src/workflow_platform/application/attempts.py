"""Coordinate durable attempts and verified Linux ownership without task acceptance."""

from __future__ import annotations

import codecs
import hashlib
import os
import time
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from threading import RLock
from typing import Any, Protocol, cast
from uuid import UUID, uuid4

import sqlalchemy as sa
from sqlalchemy.engine import Connection, Engine

from workflow_platform.adapters.process import (
    ManagedProcess,
    ProcessIdentity,
    ProcessOwnershipError,
    observed_returncode,
    reap_group,
    spawn_prepared,
    spool_path,
    stop_group,
)
from workflow_platform.domain.bindings import canonical_json
from workflow_platform.domain.models import AttemptOutcome, RetryPolicy, finite_number
from workflow_platform.domain.policy import attempt_timed_out
from workflow_platform.persistence import models as m
from workflow_platform.persistence.repositories import (
    PersistenceConflict,
    lock_transition_rows,
)


class Clock(Protocol):
    """Supply durable UTC time and a separate process-local elapsed-time source."""

    def now(self) -> datetime:
        """Return an aware UTC timestamp."""
        ...

    def monotonic(self) -> float:
        """Return monotonic elapsed seconds in this owner process."""
        ...


@dataclass
class _DatabaseClock:
    engine: Engine

    def now(self) -> datetime:
        with self.engine.connect() as connection:
            return connection.execute(sa.select(sa.func.clock_timestamp())).scalar_one()

    def monotonic(self) -> float:
        return time.monotonic()


@dataclass
class _LocalAttempt:
    process: ManagedProcess
    started_monotonic: float
    fencing_token: int


def _policy(value: Mapping[str, Any]) -> RetryPolicy:
    return RetryPolicy(value["total_attempts"], value["retry_delay_seconds"],
                       value["timeout_seconds"])


def _task_rows(connection: Connection, task_id: UUID) -> dict[str, dict[str, Any]]:
    lineage = connection.execute(
        sa.select(m.revisions.c.run_id, m.tasks.c.revision_id)
        .join(m.tasks, m.tasks.c.revision_id == m.revisions.c.id)
        .where(m.tasks.c.id == task_id)
    ).one_or_none()
    if lineage is None:
        raise PersistenceConflict("Task is absent")
    return lock_transition_rows(connection, run_id=lineage.run_id,
                                revision_id=lineage.revision_id, task_id=task_id)


def _executable(rows: dict[str, dict[str, Any]]) -> None:
    run = rows["run"]
    if run["state"] != "RUNNING" or run["cancel_requested_at"] is not None:
        raise PersistenceConflict("Run does not permit task execution")


class ProcessSupervisor:
    """Persist process observations separately from publication and task acceptance."""

    def __init__(
        self, *, engine: Engine, clock: Clock | None = None,
        termination_grace_seconds: float = 1.0,
    ) -> None:
        """Use explicit PG, clock and grace without loading host settings."""
        self.engine = engine
        self.clock = clock if clock is not None else _DatabaseClock(engine)
        self.grace = finite_number(termination_grace_seconds)
        if self.grace < 0:
            raise ValueError("Termination grace must be nonnegative")
        self._locals: dict[UUID, _LocalAttempt] = {}
        self._lock = RLock()

    def start(
        self, *, task_id: UUID, argv: tuple[str, ...], cwd: Path, stdin: bytes,
    ) -> UUID:
        """Commit a finite fenced attempt before allowing its argument-array exec.

        @relation(F005-SW-002, scope=function, role=Implementation)
        @relation(F005-SW-003, scope=function, role=Implementation)
        @relation(F005-SW-004, scope=function, role=Implementation)
        """
        if (not isinstance(argv, tuple) or not argv
                or any(not isinstance(arg, str) or "\0" in arg for arg in argv)
                or not argv[0].strip() or not isinstance(stdin, bytes)
                or not cwd.is_absolute() or not cwd.is_dir()):
            raise ValueError("Execution requires argv, bytes and an absolute workspace")
        cwd = cwd.resolve()
        started_monotonic = self.clock.monotonic()
        now = self.clock.now()
        if now.tzinfo is None or now.utcoffset() is None:
            raise ValueError("Attempt clock must supply aware UTC")
        identity = uuid4()
        with self._lock, self.engine.begin() as connection:
            rows = _task_rows(connection, task_id)
            task = rows["task"]
            _executable(rows)
            if task["completed_result_id"] is not None:
                return connection.execute(sa.select(m.task_results.c.attempt_id).where(
                    m.task_results.c.id == task["completed_result_id"]
                )).scalar_one()
            policy = _policy(task["retry_policy"])
            previous = connection.execute(sa.select(m.attempts).where(
                m.attempts.c.task_id == task_id
            ).order_by(m.attempts.c.number.desc()).limit(1).with_for_update()
            ).mappings().one_or_none()
            number, token = 1, 1
            if previous is not None:
                detail = previous["exit_detail"] or {}
                if (previous["state"] == "RUNNING"
                        and detail.get("process_outcome") == "SUCCEEDED"):
                    return cast(UUID, previous["id"])
                if previous["state"] == "RUNNING":
                    raise PersistenceConflict("Process ownership needs reconciliation")
                if (previous["state"] in {"CANCELLED", "SUCCEEDED"}
                        or previous["number"] >= policy.total_attempts
                        or previous["finished_at"] is None
                        or now < previous["finished_at"] + timedelta(
                            seconds=policy.retry_delay_seconds)):
                    raise PersistenceConflict("Attempt budget or delay blocks start")
                number = previous["number"] + 1
                token = previous["fencing_token"] + 1
            owner = ProcessIdentity.capture(os.getpid())
            if owner is None:
                raise PersistenceConflict("Execution owner cannot be identified")
            detail = {
                "phase": "PREPARED", "owner": owner.to_mapping(), "cwd": str(cwd),
                "execution_sha256": hashlib.sha256(canonical_json({
                    "argv": list(argv), "cwd": str(cwd),
                    "stdin_sha256": hashlib.sha256(stdin).hexdigest(),
                })).hexdigest(), "log_offsets": {"stdout": 0, "stderr": 0},
            }
            deadline = now + timedelta(seconds=policy.timeout_seconds)
            connection.execute(m.attempts.insert().values(
                id=identity, task_id=task_id, number=number, state="RUNNING",
                started_at=now, deadline_at=deadline, finished_at=None,
                fencing_token=token, lease_until=deadline, exit_detail=detail,
            ))
            connection.execute(m.tasks.update().where(m.tasks.c.id == task_id)
                               .values(state="RUNNING"))
        managed = None
        try:
            managed = spawn_prepared(
                attempt_id=identity, argv=argv, cwd=cwd, stdin=stdin,
            )
            self._locals[identity] = _LocalAttempt(managed, started_monotonic, token)
            with self.engine.begin() as connection:
                _task_rows(connection, task_id)
                detail = {**detail, "phase": "RUNNING",
                          "process": managed.identity.to_mapping()}
                connection.execute(m.attempts.update().where(
                    m.attempts.c.id == identity).values(exit_detail=detail))
            # Ownership is already durable. Serialize permission to exec with
            # cancellation using the run lock rather than a pre-spawn query.
            with self.engine.begin() as connection:
                _executable(_task_rows(connection, task_id))
                managed.release()
            return identity
        except BaseException:
            if managed is not None:
                managed.close_gate()
                managed.process.returncode = stop_group(managed.identity, self.grace)
            with self.engine.begin() as connection:
                rows = _task_rows(connection, task_id)
                current: int = connection.execute(sa.select(m.attempts.c.fencing_token)
                                                  .where(m.attempts.c.id == identity)
                                                  ).scalar_one()
                if current != token:
                    raise PersistenceConflict("Prepared owner was fenced") from None
                cancelled = rows["run"]["cancel_requested_at"] is not None
                outcome = (AttemptOutcome.CANCELLED if cancelled
                           else AttemptOutcome.FAILED)
                self._finish(connection, rows, identity, detail, outcome, None)
            raise

    def poll(self, *, attempt_id: UUID) -> AttemptOutcome | None:
        """Persist logs and stop at cancellation or the exact >= timeout boundary.

        A zero exit is only an observation. The task and attempt remain RUNNING
        until the result service verifies publication and commits task success.

        @relation(F005-SW-002, scope=function, role=Implementation)
        @relation(F005-SW-003, scope=function, role=Implementation)
        @relation(F005-SW-004, scope=function, role=Implementation)
        """
        with self._lock, self.engine.begin() as connection:
            task_id: UUID | None = connection.execute(sa.select(
                m.attempts.c.task_id,
            ).where(m.attempts.c.id == attempt_id)).scalar_one_or_none()
            if task_id is None:
                raise PersistenceConflict("Attempt is absent")
            rows = _task_rows(connection, task_id)
            attempt = dict(connection.execute(sa.select(m.attempts).where(
                m.attempts.c.id == attempt_id).with_for_update()).mappings().one())
            if attempt["state"] != "RUNNING":
                return AttemptOutcome(attempt["state"])
            detail = dict(attempt["exit_detail"] or {})
            local = self._locals.get(attempt_id)
            if local is not None and local.fencing_token != attempt["fencing_token"]:
                raise PersistenceConflict("Local attempt owner was fenced")
            cancelled = rows["run"]["cancel_requested_at"] is not None
            if detail.get("process_outcome") == "SUCCEEDED" and not cancelled:
                return AttemptOutcome.SUCCEEDED
            timed_out = (
                attempt_timed_out(local.started_monotonic, self.clock.monotonic(),
                                  _policy(rows["task"]["retry_policy"]).timeout_seconds)
                if local is not None else self.clock.now() >= attempt["deadline_at"]
            )
            try:
                process = ProcessIdentity.from_mapping(detail["process"])
                if cancelled or timed_out:
                    code = stop_group(process, self.grace)
                    outcome = (AttemptOutcome.CANCELLED if cancelled
                               else AttemptOutcome.TIMED_OUT)
                else:
                    code = observed_returncode(process)
                    if code is None:
                        self._logs(connection, rows, attempt_id, detail, finished=False)
                        connection.execute(m.attempts.update().where(
                            m.attempts.c.id == attempt_id).values(exit_detail=detail))
                        return None
                    # Descendants must not survive a parent that exits early.
                    extra = [pid for pid in process.members() if pid != process.pid]
                    if extra:
                        stop_group(process, self.grace)
                        outcome = AttemptOutcome.FAILED
                    else:
                        reap_group(process)
                        outcome = (AttemptOutcome.SUCCEEDED if code == 0
                                   else AttemptOutcome.FAILED)
                if local is not None:
                    local.process.process.returncode = code
                self._finish(connection, rows, attempt_id, detail, outcome, code)
                return outcome
            except (ProcessOwnershipError, KeyError) as error:
                raise PersistenceConflict("Unreconciled process owner") from error

    def _logs(
        self, connection: Connection, rows: dict[str, dict[str, Any]], attempt_id: UUID,
        detail: dict[str, Any], *, finished: bool,
    ) -> None:
        offsets = dict(detail.get("log_offsets", {}))
        sequence = connection.scalar(sa.select(
            sa.func.max(m.log_entries.c.sequence),
        ).where(m.log_entries.c.run_id == rows["run"]["id"])) or 0
        for stream in ("stdout", "stderr"):
            path = spool_path(Path(detail["cwd"]), attempt_id, stream)
            if not path.exists():
                if detail.get("phase") == "PREPARED":
                    continue
                raise PersistenceConflict("Durable process log spool is absent")
            with path.open("rb") as output:
                output.seek(offsets.get(stream, 0))
                data = output.read()
            if not finished:
                # Do not split a structured stdout line merely because the
                # process paused between writes; recovery rereads the tail.
                data = data[:data.rfind(b"\n") + 1]
            decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")
            text = decoder.decode(data, final=finished)
            offsets[stream] = (offsets.get(stream, 0) + len(data)
                               - len(decoder.getstate()[0]))
            for line in text.splitlines():
                sequence += 1
                connection.execute(m.log_entries.insert().values(
                    id=uuid4(), run_id=rows["run"]["id"], task_id=rows["task"]["id"],
                    attempt_id=attempt_id, sequence=sequence,
                    timestamp=self.clock.now(),
                    stream=stream, message=line,
                ))
        detail["log_offsets"] = offsets

    def _finish(
        self, connection: Connection, rows: dict[str, dict[str, Any]], identity: UUID,
        detail: dict[str, Any], outcome: AttemptOutcome, code: int | None,
    ) -> None:
        self._logs(connection, rows, identity, detail, finished=True)
        now = self.clock.now()
        detail.update(phase="EXITED", process_outcome=outcome.value,
                      returncode=code, observed_at=now.isoformat())
        values: dict[str, Any] = {"exit_detail": detail}
        if outcome != AttemptOutcome.SUCCEEDED:
            values.update(state=outcome.value, finished_at=now)
            policy = _policy(rows["task"]["retry_policy"])
            number: int = connection.execute(sa.select(
                m.attempts.c.number,
            ).where(m.attempts.c.id == identity)).scalar_one()
            task_state = ("CANCELLED" if outcome == AttemptOutcome.CANCELLED else
                          "RETRY_WAIT" if number < policy.total_attempts else "FAILED")
            detail["retry_not_before"] = (now + timedelta(
                seconds=policy.retry_delay_seconds)).isoformat()
            connection.execute(m.tasks.update().where(
                m.tasks.c.id == rows["task"]["id"]).values(state=task_state))
        connection.execute(m.attempts.update().where(m.attempts.c.id == identity)
                           .values(**values))

    def request_cancel(self, *, run_id: UUID) -> None:
        """Commit cancellation intent before stopping any managed execution.

        @relation(F005-SW-004, scope=function, role=Implementation)
        """
        with self.engine.begin() as connection:
            run = lock_transition_rows(connection, run_id=run_id)["run"]
            if run["state"] in {"CANCELLED", "COMPLETED", "FAILED", "REJECTED"}:
                return
            connection.execute(m.runs.update().where(m.runs.c.id == run_id).values(
                state="CANCELLING",
                cancel_requested_at=run["cancel_requested_at"] or self.clock.now(),
                state_version=run["state_version"] + 1,
            ))
            revisions = sa.select(m.revisions.c.id).where(
                m.revisions.c.run_id == run_id)
            connection.execute(m.reviews.update().where(
                m.reviews.c.revision_id.in_(revisions), m.reviews.c.state == "pending",
            ).values(state="invalidated"))
        self.recover(run_id=run_id)

    def recover(self, *, run_id: UUID) -> None:
        """Reconcile dead owners before retry and refuse uncertain ownership.

        @relation(F005-SW-002, scope=function, role=Implementation)
        @relation(F005-SW-003, scope=function, role=Implementation)
        @relation(F005-SW-004, scope=function, role=Implementation)
        """
        with self._lock, self.engine.begin() as connection:
            run = lock_transition_rows(connection, run_id=run_id)["run"]
            task_ids: list[UUID] = list(connection.execute(sa.select(m.tasks.c.id).join(
                m.revisions, m.tasks.c.revision_id == m.revisions.c.id,
            ).where(m.revisions.c.run_id == run_id)).scalars())
            cancelled = run["cancel_requested_at"] is not None
            for task_id in task_ids:
                rows = _task_rows(connection, task_id)
                attempts = connection.execute(sa.select(m.attempts).where(
                    m.attempts.c.task_id == task_id, m.attempts.c.state == "RUNNING",
                ).with_for_update()).mappings().all()
                for attempt in attempts:
                    detail = dict(attempt["exit_detail"] or {})
                    if detail.get("process_outcome") == "SUCCEEDED" and not cancelled:
                        continue
                    try:
                        owner = ProcessIdentity.from_mapping(detail["owner"])
                        if owner.is_current() and not cancelled:
                            if self.clock.now() < attempt["deadline_at"]:
                                raise PersistenceConflict("Execution has a live owner")
                        process_data = detail.get("process")
                        if process_data is None:
                            if owner.is_current():
                                raise PersistenceConflict("Prepared exec has an owner")
                            code = None  # The exec gate closes on owner death.
                        else:
                            process = ProcessIdentity.from_mapping(process_data)
                            code = stop_group(process, self.grace)
                        if cancelled:
                            outcome = AttemptOutcome.CANCELLED
                        elif self.clock.now() >= attempt["deadline_at"]:
                            outcome = AttemptOutcome.TIMED_OUT
                        else:
                            outcome = AttemptOutcome.FAILED
                        self._finish(connection, rows, attempt["id"], detail,
                                     outcome, code)
                    except (ProcessOwnershipError, KeyError) as error:
                        raise PersistenceConflict("Uncertain ownership") from error
            if cancelled:
                revisions = sa.select(m.revisions.c.id).where(
                    m.revisions.c.run_id == run_id)
                connection.execute(m.tasks.update().where(
                    m.tasks.c.revision_id.in_(revisions),
                    m.tasks.c.state != "SUCCEEDED",
                ).values(state="CANCELLED"))
                connection.execute(m.runs.update().where(m.runs.c.id == run_id).values(
                    state="CANCELLED", state_version=run["state_version"] + 1,
                ))
