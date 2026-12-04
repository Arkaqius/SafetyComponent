"""Exercise the Linux process/attempt slice of F005 with real commands and PG.

Internal facade agreed in Mail 238–241. Process success is an observation, not
permission to finalize a task before publication. Provider result validation,
workflow dispatch, reviews and full service qualification remain downstream.
Missing product code fails in test execution, before infrastructure provisioning.
"""

from __future__ import annotations

import importlib
import json
import os
import signal
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from types import ModuleType
from typing import Any, Protocol, cast
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from alembic import command
from alembic.config import Config
from fixtures.clock import ControlledClock
from fixtures.services import ServiceStack
from sqlalchemy.engine import Engine

from workflow_platform.domain.models import AttemptOutcome
from workflow_platform.persistence import models as m
from workflow_platform.persistence.repositories import (
    PersistenceConflict,
    finalize_task_result,
)
from workflow_platform.persistence.session import create_engine

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[2]
WATCHDOG_SECONDS = 10.0  # Harness deadlock protection, not a product SLA.


class Supervisor(Protocol):
    """Describe the agreed internal facade without supplying product behavior."""

    def start(
        self, *, task_id: UUID, argv: tuple[str, ...], cwd: Path, stdin: bytes
    ) -> UUID:
        """Start eligible work or return its recorded successful attempt."""
        ...

    def poll(self, *, attempt_id: UUID) -> AttemptOutcome | None:
        """Observe process completion and enforce current stop conditions."""
        ...

    def request_cancel(self, *, run_id: UUID) -> None:
        """Persist intent before stopping this run's managed processes."""
        ...

    def recover(self, *, run_id: UUID) -> None:
        """Reconcile durable ownership before allowing replacement execution."""
        ...


@pytest.fixture(scope="module")
def process_database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    """Use product migrations against an explicitly owned real PostgreSQL DB."""
    external = os.environ.get("F005_PROCESS_TEST_DATABASE_URL")
    stack: ServiceStack | None = None
    if external:
        if not os.environ.get("F005_PROCESS_TEST_FIXTURE_RUN", "").startswith("f005-"):
            pytest.fail("External PG requires the dedicated ServiceStack run identity")
        engine = create_engine(external)
    else:
        stack = ServiceStack(tmp_path_factory.mktemp("process-pg") / "services")
        stack.__enter__()
        engine = create_engine(stack.application_dsn)
    try:
        assert engine.dialect.name == "postgresql"
        configuration = Config(str(BACKEND / "alembic.ini"))
        configuration.set_main_option("script_location", str(BACKEND / "migrations"))
        with engine.begin() as connection:
            configuration.attributes["connection"] = connection
            command.upgrade(configuration, "head")
        yield engine
    finally:
        engine.dispose()
        if stack is not None:
            stack.close()


def _product() -> ModuleType:
    """Turn an absent agreed seam into an executed RED, never collection error."""
    try:
        module = importlib.import_module("workflow_platform.application.attempts")
    except ModuleNotFoundError as error:
        if error.name not in {
            "workflow_platform.application.attempts",
            "workflow_platform.adapters",
            "workflow_platform.adapters.process",
        }:
            raise
        pytest.fail(f"T016 process supervision is absent: {error.name}")
    if not callable(getattr(module, "ProcessSupervisor", None)):
        pytest.fail("T016 must provide the agreed ProcessSupervisor facade")
    if sys.platform != "linux":
        pytest.fail("Run process tests in the Linux runner; Windows is author-only")
    return module


@dataclass
class Harness:
    """Keep fixture lineage and independent SQL observations in one place."""

    module: ModuleType
    engine: Engine
    clock: ControlledClock
    run_id: UUID
    task_id: UUID
    cwd: Path

    def supervisor(self) -> Supervisor:
        """Create a fresh facade sharing only durable PG and controlled time."""
        return cast(Supervisor, self.module.ProcessSupervisor(
            engine=self.engine, clock=self.clock, termination_grace_seconds=0.05
        ))

    def rows(self, table: sa.Table) -> list[dict[str, Any]]:
        """Read freshly committed rows independently of the supervisor session."""
        key = table.c.run_id if table is m.log_entries else table.c.task_id
        identity = self.run_id if table is m.log_entries else self.task_id
        with self.engine.connect() as connection:
            return [dict(row) for row in connection.execute(
                sa.select(table).where(key == identity)
            ).mappings()]

    def attempt(self, identity: UUID) -> dict[str, Any]:
        """Retrieve exactly one durable attempt from a fresh connection."""
        return next(row for row in self.rows(m.attempts) if row["id"] == identity)


def _harness(
    request: pytest.FixtureRequest, tmp_path: Path, *, total: int = 2,
    delay: float = 4.0, timeout: float = 60.0,
) -> Harness:
    module = _product()  # Must precede lazy real infrastructure setup for RED.
    engine = cast(Engine, request.getfixturevalue("process_database"))
    project_id, run_id, revision_id, task_id = (uuid4() for _ in range(4))
    digest = uuid4().hex * 2
    with engine.begin() as connection:
        # Match the database time source used by finalize_task_result. Controlled
        # offsets remain local to each scenario; never modify PG/system clocks.
        now = connection.scalar(sa.select(sa.func.clock_timestamp()))
        assert now is not None and now.utcoffset() is not None
        connection.execute(m.projects.insert().values(
            id=project_id, name="T015 fixture", created_at=now
        ))
        connection.execute(m.template_versions.insert().values(
            template_id=str(run_id), version_sha256=digest, schema_version=1,
            display_name="T015", parameter_schema={}, manifest={}
        ))
        connection.execute(m.runs.insert().values(
            id=run_id, project_id=project_id, template_id=str(run_id),
            template_version=digest, state="RUNNING", current_revision_id=None,
            state_version=1, cancel_requested_at=None, created_at=now
        ))
        connection.execute(m.revisions.insert().values(
            id=revision_id, run_id=run_id, sequence=1, parent_revision_id=None,
            correction_decision_id=None, correction_instructions="", scope="T015",
            parameters={}, input_artifact_refs=[], input_binding_sha256=digest,
            tool_snapshot={}, created_at=now
        ))
        connection.execute(m.runs.update().where(m.runs.c.id == run_id).values(
            current_revision_id=revision_id
        ))
        connection.execute(m.tasks.insert().values(
            id=task_id, revision_id=revision_id, stage_key="process", task_key="cmd",
            state="PENDING", completed_result_id=None, retry_policy={
                "total_attempts": total, "retry_delay_seconds": delay,
                "timeout_seconds": timeout,
            }
        ))
    return Harness(module, engine, ControlledClock(instant=now), run_id,
                   task_id, tmp_path)


def _until(check: Callable[[], Any]) -> Any:
    deadline = time.monotonic() + WATCHDOG_SECONDS
    while True:
        result = check()
        if result:
            return result
        if time.monotonic() >= deadline:
            pytest.fail("Fixture handshake/cleanup exceeded harness watchdog")
        time.sleep(0.01)


def _outcome(supervisor: Supervisor, attempt_id: UUID) -> AttemptOutcome:
    return cast(AttemptOutcome, _until(lambda: supervisor.poll(attempt_id=attempt_id)))


def _argv(source: str, *arguments: str) -> tuple[str, ...]:
    return (sys.executable, "-c", source, *arguments)


def _start(supervisor: Supervisor, harness: Harness, argv: tuple[str, ...],
           payload: bytes = b"") -> UUID:
    return supervisor.start(task_id=harness.task_id, argv=argv,
                            cwd=harness.cwd, stdin=payload)


def _identity(pid: int) -> str | None:
    try:
        # /proc stat starts with pid (comm); comm can itself contain spaces.
        return Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[19]
    except FileNotFoundError:
        return None


def _cleanup(identities: dict[int, str]) -> None:
    for pid, start_time in identities.items():
        if _identity(pid) == start_time:
            try:
                os.kill(pid, signal.SIGKILL)
            except ProcessLookupError:
                pass
        try:
            os.waitpid(pid, os.WNOHANG)
        except ChildProcessError:
            pass


def _tree_command(harness: Harness) -> tuple[tuple[str, ...], Path]:
    handshake = harness.cwd / "tree.json"
    child = (
        "import pathlib,os,signal,time; "
        "signal.signal(signal.SIGTERM,signal.SIG_IGN); "
        "pathlib.Path('child-ready').write_text(str(os.getpid())); time.sleep(300)"
    )
    source = f"""
import json, os, pathlib, signal, subprocess, sys, time
signal.signal(signal.SIGTERM, signal.SIG_IGN)
child = subprocess.Popen([sys.executable, '-c', {child!r}])
while not pathlib.Path('child-ready').exists():
    time.sleep(0.005)
def identity(pid):
    return pathlib.Path(f'/proc/{{pid}}/stat').read_text().rsplit(')', 1)[1].split()[19]
pathlib.Path({str(handshake)!r}).write_text(json.dumps({{
    'parent': os.getpid(), 'child': child.pid, 'group': os.getpgrp(),
    'identities': {{str(p): identity(p) for p in (os.getpid(), child.pid)}}
}}))
time.sleep(300)
"""
    return _argv(source), handshake


def _tree(handshake: Path) -> dict[str, Any]:
    def read() -> dict[str, Any] | None:
        try:
            return cast(dict[str, Any], json.loads(handshake.read_text()))
        except (FileNotFoundError, json.JSONDecodeError):
            return None
    return cast(dict[str, Any], _until(read))


def test_F005_SW_016_F005_SW_017_captures_real_streams_and_input(
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:
    """F005-SW-016/F005-SW-017 process IO preserves declared bytes and streams.

    @relation(F005-SW-016, scope=function, role=Test)
    @relation(F005-SW-017, scope=function, role=Test)
    """
    harness = _harness(request, tmp_path)
    supervisor = harness.supervisor()
    payload = {"scope": "inspect only", "skill": "versioned skill bytes\nΩ",
               "input_artifact_refs": [{"id": str(uuid4()), "sha256": "a" * 64,
                                        "size_bytes": 3}]}
    opaque = "literal ; $(touch unwanted) & spaced argument"
    source = (
        "import json,sys; data=json.load(sys.stdin); "
        "print(json.dumps({'received':data,'argv':sys.argv[1:]})); "
        "print('diagnostic stderr Ω',file=sys.stderr)"
    )
    attempt_id = _start(supervisor, harness, _argv(source, opaque),
                        json.dumps(payload).encode())
    assert _outcome(supervisor, attempt_id) == AttemptOutcome.SUCCEEDED
    entries = harness.rows(m.log_entries)
    assert entries and all(row["attempt_id"] == attempt_id for row in entries)
    assert all(row["task_id"] == harness.task_id for row in entries)
    assert len({row["sequence"] for row in entries}) == len(entries)
    stdout = "\n".join(row["message"] for row in entries if row["stream"] == "stdout")
    stderr = "\n".join(row["message"] for row in entries if row["stream"] == "stderr")
    assert json.loads(stdout) == {"received": payload, "argv": [opaque]}
    assert "diagnostic stderr Ω" in stderr
    assert not (tmp_path / "unwanted").exists()
    assert harness.attempt(attempt_id)["exit_detail"]["returncode"] == 0
    assert harness.attempt(attempt_id)["state"] == "RUNNING"
    with harness.engine.connect() as connection:
        task = connection.execute(sa.select(m.tasks).where(
            m.tasks.c.id == harness.task_id
        )).mappings().one()
        assert task["state"] == "RUNNING" and task["completed_result_id"] is None
        assert connection.scalar(sa.select(sa.func.count()).select_from(
            m.task_results).where(m.task_results.c.task_id == harness.task_id)) == 0


def test_F005_SW_003_records_attempt_before_spawn_and_failure(
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:
    """F005-SW-003 commits start/deadline before command-side PG observation.

    @relation(F005-SW-003, scope=function, role=Test)
    """
    harness = _harness(request, tmp_path)
    supervisor = harness.supervisor()
    # A separate real process/connection observes the DB before signaling exit.
    script = """
import json, pathlib, psycopg, sys
dsn = sys.stdin.buffer.read().decode()
with psycopg.connect(dsn) as conn:
    row = conn.execute('SELECT number, started_at, deadline_at FROM attempts '
                       'WHERE task_id=%s', (sys.argv[1],)).fetchone()
assert row is not None and row[0] == 1 and row[2] > row[1]
pathlib.Path('observed-start').write_text(json.dumps([row[0], row[1].isoformat(),
                                                   row[2].isoformat()]))
print('success text cannot override exit=7')
sys.exit(7)
"""
    attempt_id = _start(supervisor, harness, _argv(script, str(harness.task_id)),
                        harness.engine.url.set(drivername="postgresql").render_as_string(
                            hide_password=False
                        ).encode())
    assert _outcome(supervisor, attempt_id) == AttemptOutcome.FAILED
    observed = json.loads((tmp_path / "observed-start").read_text())
    row = harness.attempt(attempt_id)
    assert observed == [
        1, row["started_at"].isoformat(), row["deadline_at"].isoformat()
    ]
    assert row["started_at"] == harness.clock.now()
    assert row["deadline_at"] == row["started_at"] + timedelta(seconds=60)
    assert row["finished_at"] is not None and row["state"] == "FAILED"
    assert row["exit_detail"]["returncode"] == 7


@pytest.mark.parametrize("offset", [-0.125, 0.0, 0.125], ids=["below", "at", "above"])
def test_F005_SW_003_timeout_boundary_stops_real_process_group(
    request: pytest.FixtureRequest, tmp_path: Path, offset: float,
) -> None:
    """F005-SW-003 integrates the >= boundary with actual descendant stopping.

    @relation(F005-SW-003, scope=function, role=Test)
    """
    harness = _harness(request, tmp_path, timeout=8)
    supervisor = harness.supervisor()
    argv, handshake = _tree_command(harness)
    attempt_id = _start(supervisor, harness, argv)
    tree = _tree(handshake)
    identities = {int(pid): value for pid, value in tree["identities"].items()}
    try:
        assert tree["group"] == tree["parent"] != os.getpgrp()
        harness.clock.advance(8 + offset)
        outcome = supervisor.poll(attempt_id=attempt_id)
        if offset < 0:
            assert outcome is None
            assert harness.attempt(attempt_id)["state"] == "RUNNING"
            assert all(_identity(pid) == value for pid, value in identities.items())
            harness.clock.advance(-offset)
            outcome = _outcome(supervisor, attempt_id)
        elif outcome is None:
            outcome = _outcome(supervisor, attempt_id)
        assert outcome == AttemptOutcome.TIMED_OUT
        row = harness.attempt(attempt_id)
        assert row["state"] == "TIMED_OUT" and row["finished_at"] is not None
        _until(lambda: all(_identity(pid) is None for pid in identities))
    finally:
        _cleanup(identities)


@pytest.mark.parametrize("recovery", [False, True], ids=["same-owner", "fresh-owner"])
def test_F005_SW_003_retry_delay_budget_and_recovery(
    request: pytest.FixtureRequest, tmp_path: Path, recovery: bool,
) -> None:
    """F005-SW-003 honors persisted not-before and includes the initial attempt.

    @relation(F005-SW-003, scope=function, role=Test)
    """
    harness = _harness(request, tmp_path, total=2, delay=4)
    supervisor = harness.supervisor()
    argv = _argv("import sys; sys.exit(9)")
    first = _start(supervisor, harness, argv)
    assert _outcome(supervisor, first) == AttemptOutcome.FAILED
    finished = harness.attempt(first)["finished_at"]
    assert finished is not None
    if recovery:
        supervisor = harness.supervisor()
        supervisor.recover(run_id=harness.run_id)
    harness.clock.advance(3.875)
    with pytest.raises(PersistenceConflict):
        _start(supervisor, harness, argv)
    assert len(harness.rows(m.attempts)) == 1
    harness.clock.advance(0.125)
    second = _start(supervisor, harness, argv)
    assert second != first
    assert _outcome(supervisor, second) == AttemptOutcome.FAILED
    assert harness.attempt(second)["started_at"] >= finished + timedelta(seconds=4)
    harness.clock.advance(4)
    with pytest.raises(PersistenceConflict):
        _start(harness.supervisor(), harness, argv)
    assert sorted(row["number"] for row in harness.rows(m.attempts)) == [1, 2]


def test_F005_SW_003_retry_can_recover_within_budget(
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:
    """F005-SW-003 allows a real second command to succeed within the budget.

    @relation(F005-SW-003, scope=function, role=Test)
    """
    harness = _harness(request, tmp_path, total=2)
    supervisor = harness.supervisor()
    first = _start(supervisor, harness, _argv("raise SystemExit(4)"))
    assert _outcome(supervisor, first) == AttemptOutcome.FAILED
    harness.clock.advance(4)
    second = _start(supervisor, harness, _argv("print('recovered')"))
    assert _outcome(supervisor, second) == AttemptOutcome.SUCCEEDED
    assert len(harness.rows(m.attempts)) == 2
    assert harness.attempt(first)["state"] == "FAILED"
    assert harness.attempt(second)["state"] == "RUNNING"  # Mail 240 boundary.


def test_F005_SW_002_process_success_waits_for_finalize_and_is_not_replayed(
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:
    """F005-SW-002 recovers captured success without rerunning the command.

    @relation(F005-SW-002, scope=function, role=Test)
    """
    harness = _harness(request, tmp_path)
    supervisor = harness.supervisor()
    argv = _argv("from pathlib import Path; "
                 "p=Path('invocations'); p.write_bytes(p.read_bytes()+b'x' "
                 "if p.exists() else b'x'); print('done')")
    attempt_id = _start(supervisor, harness, argv)
    assert _outcome(supervisor, attempt_id) == AttemptOutcome.SUCCEEDED
    fresh = harness.supervisor()
    fresh.recover(run_id=harness.run_id)
    assert fresh.poll(attempt_id=attempt_id) == AttemptOutcome.SUCCEEDED
    assert _start(fresh, harness, argv) == attempt_id
    assert harness.attempt(attempt_id)["state"] == "RUNNING"
    result_id = uuid4()
    with harness.engine.begin() as connection:
        row = harness.attempt(attempt_id)
        finalize_task_result(
            connection, task_id=harness.task_id, attempt_id=attempt_id,
            result_id=result_id, expected_fencing_token=row["fencing_token"],
            result={"id": result_id, "task_id": harness.task_id,
                    "attempt_id": attempt_id, "contract_version": "1",
                    "status": "SUCCEEDED", "structured_data": {},
                    "artifact_ids": [], "diagnostic_refs": []},
        )
    restored = harness.supervisor()
    restored.recover(run_id=harness.run_id)
    assert _start(restored, harness, argv) == attempt_id
    assert harness.attempt(attempt_id)["state"] == "SUCCEEDED"
    assert (tmp_path / "invocations").read_bytes() == b"x"
    assert len(harness.rows(m.attempts)) == 1


def _owner(harness: Harness, argv: tuple[str, ...]) -> subprocess.Popen[bytes]:
    source = """
import json, pathlib, sys, time
from datetime import datetime
from fixtures.clock import ControlledClock
from workflow_platform.application.attempts import ProcessSupervisor
from workflow_platform.persistence.session import create_engine
from uuid import UUID
request=json.load(sys.stdin)
engine=create_engine(request['dsn'])
supervisor=ProcessSupervisor(engine=engine,
    clock=ControlledClock(instant=datetime.fromisoformat(request['now'])),
    termination_grace_seconds=0.05)
attempt=supervisor.start(task_id=UUID(request['task']), argv=tuple(request['argv']),
                         cwd=pathlib.Path(request['cwd']), stdin=b'')
pathlib.Path(request['cwd'],'owner-ready').write_text(str(attempt))
time.sleep(300)
"""
    owner = subprocess.Popen(_argv(source), stdin=subprocess.PIPE,
                             stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
    assert owner.stdin is not None
    owner.stdin.write(json.dumps({
        "dsn": harness.engine.url.render_as_string(hide_password=False),
        "now": harness.clock.now().isoformat(), "task": str(harness.task_id),
        "argv": argv, "cwd": str(harness.cwd),
    }).encode())
    owner.stdin.close()
    return owner


@pytest.mark.parametrize(
    "cancel", [False, True], ids=["expired-deadline", "cancel-intent"]
)
def test_F005_SW_002_F005_SW_004_restart_reaps_orphan_before_replacement(
    request: pytest.FixtureRequest, tmp_path: Path, cancel: bool,
) -> None:
    """F005-SW-002/F005-SW-004 recover actual ownership after owner process death.

    @relation(F005-SW-002, scope=function, role=Test)
    @relation(F005-SW-004, scope=function, role=Test)
    """
    harness = _harness(request, tmp_path, timeout=8, delay=0)
    argv, handshake = _tree_command(harness)
    owner = _owner(harness, argv)
    identities: dict[int, str] = {}
    try:
        tree = _tree(handshake)
        identities = {int(pid): value for pid, value in tree["identities"].items()}
        _until(lambda: (tmp_path / "owner-ready").exists())
        attempt_id = UUID((tmp_path / "owner-ready").read_text())
        old_token = harness.attempt(attempt_id)["fencing_token"]
        if cancel:
            # Crash boundary after intent commit and before managed stop. This
            # synthetic transaction does not replace later run/review services.
            with harness.engine.begin() as connection:
                connection.execute(m.runs.update().where(
                    m.runs.c.id == harness.run_id
                ).values(cancel_requested_at=harness.clock.now(), state="CANCELLING"))
        owner.kill()
        owner.wait(timeout=WATCHDOG_SECONDS)
        assert all(_identity(pid) == value for pid, value in identities.items())
        if not cancel:
            harness.clock.advance(8)
        # A restarted owner has no meaningful previous monotonic epoch.
        harness.clock = ControlledClock(instant=harness.clock.now())
        restored = harness.supervisor()
        restored.recover(run_id=harness.run_id)
        _until(lambda: all(_identity(pid) is None for pid in identities))
        expected = "CANCELLED" if cancel else "TIMED_OUT"
        assert harness.attempt(attempt_id)["state"] == expected
        stale_result_id = uuid4()
        with harness.engine.begin() as connection, pytest.raises(PersistenceConflict):
            finalize_task_result(
                connection, task_id=harness.task_id, attempt_id=attempt_id,
                result_id=stale_result_id, expected_fencing_token=old_token,
                result={"id": stale_result_id, "task_id": harness.task_id,
                        "attempt_id": attempt_id, "contract_version": "1",
                        "status": "SUCCEEDED", "structured_data": {},
                        "artifact_ids": [], "diagnostic_refs": []},
            )
        if cancel:
            with pytest.raises(PersistenceConflict):
                _start(restored, harness, _argv("print('must not start')"))
            with harness.engine.connect() as connection:
                assert connection.scalar(sa.select(m.runs.c.cancel_requested_at).where(
                    m.runs.c.id == harness.run_id
                )) is not None
            assert len(harness.rows(m.attempts)) == 1
        else:
            replacement = _start(restored, harness, _argv("print('replacement')"))
            assert harness.attempt(replacement)["number"] == 2
            assert harness.attempt(replacement)["fencing_token"] > old_token
            assert _outcome(restored, replacement) == AttemptOutcome.SUCCEEDED
    finally:
        if owner.poll() is None:
            owner.kill()
        owner.wait(timeout=WATCHDOG_SECONDS)
        if owner.stderr is not None:
            owner.stderr.close()
        _cleanup(identities)


def test_F005_SW_004_F005_SW_017_cancel_stops_descendants_not_unrelated_process(
    request: pytest.FixtureRequest, tmp_path: Path,
) -> None:
    """F005-SW-004/F005-SW-017 cancellation stops only the managed process group.

    @relation(F005-SW-004, scope=function, role=Test)
    @relation(F005-SW-017, scope=function, role=Test)
    """
    harness = _harness(request, tmp_path)
    supervisor = harness.supervisor()
    argv, handshake = _tree_command(harness)
    unrelated = subprocess.Popen(_argv("import time; time.sleep(300)"),
                                 start_new_session=True)
    identities: dict[int, str] = {}
    try:
        attempt_id = _start(supervisor, harness, argv)
        tree = _tree(handshake)
        identities = {int(pid): value for pid, value in tree["identities"].items()}
        supervisor.request_cancel(run_id=harness.run_id)
        with harness.engine.connect() as connection:
            assert connection.scalar(sa.select(m.runs.c.cancel_requested_at).where(
                m.runs.c.id == harness.run_id
            )) is not None
        assert _outcome(supervisor, attempt_id) == AttemptOutcome.CANCELLED
        _until(lambda: all(_identity(pid) is None for pid in identities))
        assert unrelated.poll() is None
        row = harness.attempt(attempt_id)
        assert row["state"] == "CANCELLED" and row["finished_at"] is not None
        with pytest.raises(PersistenceConflict):
            _start(harness.supervisor(), harness, _argv("print('forbidden')"))
        assert len(harness.rows(m.attempts)) == 1
    finally:
        _cleanup(identities)
        if unrelated.poll() is None:
            unrelated.kill()
        unrelated.wait(timeout=WATCHDOG_SECONDS)
