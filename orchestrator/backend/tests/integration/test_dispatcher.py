"""T017 durable-dispatch RED baseline, not Prefect or product acceptance.

Internal seams and counterexamples are recorded on sc-skd4e04ece5fd8761c19d9.
Only the remote submission port is simulated; all application observations use
real migrated PostgreSQL. Reuse the accepted primitive persistence fixtures.
"""

from __future__ import annotations

import importlib
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from datetime import datetime
from threading import Event
from typing import Any
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from fixtures.clock import ControlledClock, FaultHooks, InjectedFault
from sqlalchemy import Engine
from workflow_platform.persistence import models as m
from workflow_platform.persistence.repositories import PersistenceConflict

from . import test_persistence as primitive
from .test_persistence import Product, Records

pytestmark = pytest.mark.integration
database = primitive.database
product = primitive.product
records = primitive.records


@dataclass
class SubmissionPort:
    """Model only remote idempotent acceptance and a lost transport response."""

    accepted: dict[str, UUID] = field(default_factory=dict)
    submissions: list[tuple[str, dict[str, Any]]] = field(default_factory=list)
    lookups: list[str] = field(default_factory=list)
    lose_response: bool = False
    entered: Event | None = None
    release: Event | None = None

    def find(self, *, submission_key: str) -> UUID | None:
        """Expose the remote identity after acceptance even if its response was lost."""
        self.lookups.append(submission_key)
        return self.accepted.get(submission_key)

    def submit(self, *, submission_key: str, payload: dict[str, Any]) -> UUID:
        """Record each network call and accept one remote flow per stable key."""
        self.submissions.append((submission_key, dict(payload)))
        identity = self.accepted.setdefault(submission_key, uuid4())
        if self.entered is not None:
            self.entered.set()
        if self.release is not None and not self.release.wait(10):
            raise AssertionError("Harness watchdog: submission did not release")
        if self.lose_response:
            self.lose_response = False
            raise TimeoutError("Synthetic response lost after remote acceptance")
        return identity


@dataclass
class DispatchFixture:
    """Keep synthetic lineage, clock and transport separate from product policy."""

    engine: Engine
    rows: Records
    clock: ControlledClock
    port: SubmissionPort = field(default_factory=SubmissionPort)
    faults: FaultHooks = field(default_factory=FaultHooks)

    def dispatcher(self) -> Any:
        """Load the future product only during execution, preserving collection."""
        try:
            module = importlib.import_module("workflow_platform.dispatcher.service")
        except ModuleNotFoundError as error:
            if error.name not in {
                "workflow_platform.dispatcher", "workflow_platform.dispatcher.service",
            }:
                raise
            pytest.fail("T018 durable dispatcher is absent", pytrace=False)
        return module.Dispatcher(
            engine=self.engine, submission_port=self.port, clock=self.clock,
            fault_hook=self.faults, lease_seconds=10, retry_seconds=2,
        )

    def read(self, table: sa.Table, identity: UUID) -> dict[str, Any]:
        """Observe committed rows through an independent connection."""
        with self.engine.connect() as observer:
            return dict(observer.execute(sa.select(table).where(
                table.c.id == identity,
            )).mappings().one())

    def event(self) -> dict[str, Any]:
        """Read this run's unique synthetic transition."""
        return self.read(m.outbox_events, self.rows.id("outbox_events"))

    def deliveries(self) -> list[dict[str, Any]]:
        """Read only correlated persisted segments, never a dispatcher's cache."""
        with self.engine.connect() as observer:
            return [dict(row) for row in observer.execute(sa.select(m.segments).where(
                m.segments.c.transition_key == self.event()["transition_key"],
            )).mappings()]


@pytest.fixture
def dispatch(database: Engine, product: Product, records: Records) -> DispatchFixture:
    """Seed a real queued event without invoking downstream decision policy."""
    del product  # Ensures imported primitive-fixture dependencies are registered.
    now = datetime.now().astimezone()
    clock = ControlledClock(instant=now)
    event = dict(records.rows["outbox_events"])
    event.update(kind="work", payload={
        "transition_key": event["transition_key"],
        "run_id": str(records.id("runs")),
        "revision_id": str(records.id("revisions")),
        "segment_kind": "work",
        "template_version": records.rows["runs"]["template_version"],
    })
    with database.begin() as connection:
        connection.execute(m.runs.update().where(
            m.runs.c.id == records.id("runs"),
        ).values(state="QUEUED"))
        connection.execute(m.tasks.update().where(
            m.tasks.c.id == records.id("tasks"),
        ).values(state="PENDING"))
        connection.execute(m.outbox_events.insert().values(event))
    return DispatchFixture(database, records, clock)


def _recover(fixture: DispatchFixture) -> None:
    """Recreate the dispatcher and invoke the downstream reconciliation entry."""
    dispatcher = fixture.dispatcher()
    module = importlib.import_module("workflow_platform.dispatcher.reconcile")
    module.reconcile(dispatcher=dispatcher, event_id=fixture.rows.id("outbox_events"))


@pytest.mark.parametrize("boundary", [
    "before_submit", "after_submit", "before_ack", "after_ack",
])
def test_F005_SW_002_F005_SW_011_F005_SW_020_reconcile_commit_boundaries(
    dispatch: DispatchFixture, boundary: str,
) -> None:
    """F005-SW-002/011/020: restart reconciles a single durable flow identity.

    @relation(F005-SW-002, scope=function, role=Test)
    @relation(F005-SW-011, scope=function, role=Test)
    @relation(F005-SW-020, scope=function, role=Test)
    """
    dispatcher = dispatch.dispatcher()
    dispatch.faults.arm(boundary)
    with pytest.raises(InjectedFault, match=boundary):
        dispatcher.dispatch_once(event_id=dispatch.rows.id("outbox_events"))
    if boundary == "before_submit":
        assert dispatch.port.accepted == {}
        assert dispatch.event()["delivery_reference"] is None
    else:
        assert len(dispatch.port.accepted) == 1
    dispatch.clock.advance(12)
    _recover(dispatch)
    _recover(dispatch)
    key = dispatch.event()["transition_key"]
    assert set(dispatch.port.accepted) == {key}
    assert len(dispatch.port.submissions) == 1
    assert dispatch.port.submissions[0][1] == dispatch.event()["payload"]
    assert dispatch.event()["delivery_reference"] == str(dispatch.port.accepted[key])
    segments = dispatch.deliveries()
    assert len(segments) == 1
    assert segments[0]["prefect_flow_run_id"] == dispatch.port.accepted[key]
    assert segments[0]["run_id"] == dispatch.rows.id("runs")
    assert segments[0]["revision_id"] == dispatch.rows.id("revisions")


def test_F005_SW_011_lost_prefect_response_reuses_submission_key(
    dispatch: DispatchFixture,
) -> None:
    """F005-SW-011: transport uncertainty cannot create a new logical delivery.

    @relation(F005-SW-011, scope=function, role=Test)
    """
    dispatcher = dispatch.dispatcher()
    dispatch.port.lose_response = True
    dispatcher.dispatch_once(event_id=dispatch.rows.id("outbox_events"))
    event = dispatch.event()
    assert event["delivery_reference"] is None
    assert event["retry_at"] is not None
    dispatch.dispatcher().dispatch_once(event_id=dispatch.rows.id("outbox_events"))
    assert len(dispatch.port.submissions) == 1, "Retry backoff must be respected"
    dispatch.clock.advance(12)
    _recover(dispatch)
    assert event["transition_key"] in dispatch.port.lookups
    assert len(dispatch.port.submissions) == 1
    assert dispatch.event()["delivery_reference"] == str(
        dispatch.port.accepted[event["transition_key"]],
    )


def test_F005_SW_011_live_lease_prevents_competing_submission(
    dispatch: DispatchFixture,
) -> None:
    """F005-SW-011: a racing dispatcher cannot deliver the live owner's event.

    @relation(F005-SW-011, scope=function, role=Test)
    """
    first, second = dispatch.dispatcher(), dispatch.dispatcher()
    dispatch.port.entered, dispatch.port.release = Event(), Event()
    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(first.dispatch_once,
                             event_id=dispatch.rows.id("outbox_events"))
        try:
            assert dispatch.port.entered.wait(10), "Dispatcher never reached transport"
            lease = dispatch.event()["lease_until"]
            assert lease is not None and lease > dispatch.clock.now()
            second.dispatch_once(event_id=dispatch.rows.id("outbox_events"))
            assert len(dispatch.port.submissions) == 1
        finally:
            dispatch.port.release.set()
        future.result(timeout=10)
    assert len(dispatch.deliveries()) == 1


def test_F005_SW_002_F005_SW_024_recorded_success_is_reused(
    dispatch: DispatchFixture,
) -> None:
    """F005-SW-002/024: replay returns the persisted result without adapter work.

    @relation(F005-SW-002, scope=function, role=Test)
    @relation(F005-SW-024, scope=function, role=Test)
    """
    result = dispatch.rows.rows["task_results"]
    with dispatch.engine.begin() as connection:
        connection.execute(m.task_results.insert().values(result))
        connection.execute(m.tasks.update().where(
            m.tasks.c.id == dispatch.rows.id("tasks"),
        ).values(state="SUCCEEDED", completed_result_id=result["id"]))

    def forbidden(**_: Any) -> dict[str, Any]:
        pytest.fail("Completed logical task was re-executed")

    for _ in range(2):
        returned = dispatch.dispatcher().execute_task(
            task_id=dispatch.rows.id("tasks"), runner=forbidden,
        )
        assert returned == result["id"]
    assert dispatch.read(m.task_results, result["id"]) == result


def test_F005_SW_002_pending_review_segment_exits_without_execution(
    dispatch: DispatchFixture,
) -> None:
    """F005-SW-002: a finite HIL segment returns with its pending review intact.

    @relation(F005-SW-002, scope=function, role=Test)
    """
    with dispatch.engine.begin() as connection:
        connection.execute(m.runs.update().where(
            m.runs.c.id == dispatch.rows.id("runs"),
        ).values(state="WAITING_REVIEW"))
        connection.execute(m.task_results.insert().values(
            dispatch.rows.rows["task_results"],
        ))
        connection.execute(m.tasks.update().where(
            m.tasks.c.id == dispatch.rows.id("tasks"),
        ).values(state="SUCCEEDED",
                 completed_result_id=dispatch.rows.id("task_results")))
        connection.execute(m.attempts.update().where(
            m.attempts.c.id == dispatch.rows.id("attempts"),
        ).values(state="SUCCEEDED", finished_at=dispatch.clock.now()))
    review = dispatch.read(m.reviews, dispatch.rows.id("reviews"))

    def forbidden(**_: Any) -> dict[str, Any]:
        pytest.fail("Pending review retained or resumed task execution")

    with ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(dispatch.dispatcher().execute_segment,
                             transition_key=dispatch.rows.rows["segments"]["transition_key"],
                             task_runner=forbidden)
        assert future.result(timeout=10) is None
    _recover(dispatch)
    assert dispatch.port.submissions == []
    assert dispatch.read(m.reviews, review["id"]) == review
    assert dispatch.read(m.runs, dispatch.rows.id("runs"))["state"] == "WAITING_REVIEW"
    with dispatch.engine.connect() as observer:
        assert observer.scalar(sa.select(sa.func.count()).select_from(
            m.attempts,
        ).where(m.attempts.c.task_id == dispatch.rows.id("tasks"),
                m.attempts.c.state == "RUNNING")) == 0


@pytest.mark.parametrize("during_submit", [False, True])
def test_F005_SW_004_cancel_fences_queued_or_inflight_delivery(
    dispatch: DispatchFixture, during_submit: bool,
) -> None:
    """F005-SW-004: persisted intent fences work even after remote acceptance.

    @relation(F005-SW-004, scope=function, role=Test)
    """
    dispatcher = dispatch.dispatcher()
    if during_submit:
        dispatch.faults.arm("after_submit")
        with pytest.raises(InjectedFault):
            dispatcher.dispatch_once(event_id=dispatch.rows.id("outbox_events"))
    with dispatch.engine.begin() as connection:
        connection.execute(m.runs.update().where(
            m.runs.c.id == dispatch.rows.id("runs"),
        ).values(state="CANCELLING", cancel_requested_at=dispatch.clock.now()))
        connection.execute(m.reviews.update().where(
            m.reviews.c.id == dispatch.rows.id("reviews"),
        ).values(state="invalidated"))
    calls = len(dispatch.port.submissions)
    dispatch.clock.advance(12)
    _recover(dispatch)

    def forbidden(**_: Any) -> dict[str, Any]:
        pytest.fail("Cancelled run dispatched task work")

    with pytest.raises(PersistenceConflict):
        dispatch.dispatcher().execute_task(
            task_id=dispatch.rows.id("tasks"), runner=forbidden,
        )
    assert len(dispatch.port.submissions) == calls
    run = dispatch.read(m.runs, dispatch.rows.id("runs"))
    assert run["cancel_requested_at"] is not None
    assert run["state"] == "CANCELLING", "Existing managed attempt has not stopped"
    review = dispatch.read(m.reviews, dispatch.rows.id("reviews"))
    assert review["state"] == "invalidated"


def test_F005_SW_002_stale_attempt_cannot_commit_after_lease_replacement(
    dispatch: DispatchFixture,
) -> None:
    """F005-SW-002: the dispatcher rejects an old owner's successful envelope.

    @relation(F005-SW-002, scope=function, role=Test)
    """
    dispatcher = dispatch.dispatcher()
    with dispatch.engine.begin() as connection:
        connection.execute(m.runs.update().where(
            m.runs.c.id == dispatch.rows.id("runs"),
        ).values(state="RUNNING"))
        # Existing expired synthetic attempt remains history, not live ownership.
        connection.execute(m.attempts.update().where(
            m.attempts.c.id == dispatch.rows.id("attempts"),
        ).values(state="FAILED", finished_at=dispatch.clock.now()))

    def fenced(**invocation: Any) -> dict[str, Any]:
        with dispatch.engine.begin() as connection:
            connection.execute(m.attempts.update().where(
                m.attempts.c.id == invocation["attempt_id"],
            ).values(fencing_token=invocation["fencing_token"] + 1))
        return {"contract_version": "1", "status": "SUCCEEDED",
                "structured_data": {"obsolete": True}, "artifact_ids": [],
                "diagnostic_refs": []}

    with pytest.raises(PersistenceConflict):
        dispatcher.execute_task(task_id=dispatch.rows.id("tasks"), runner=fenced)
    task = dispatch.read(m.tasks, dispatch.rows.id("tasks"))
    assert task["completed_result_id"] is None
    with dispatch.engine.connect() as observer:
        assert observer.scalar(sa.select(sa.func.count()).select_from(
            m.task_results,
        ).where(m.task_results.c.task_id == dispatch.rows.id("tasks"))) == 0
