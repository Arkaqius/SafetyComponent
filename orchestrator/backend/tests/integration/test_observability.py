"""T019 persisted observability baseline; UI interaction is downstream scope.

Internal seams and expected counterexamples precede authoring in Beads
sc-skcbe5ed8546369f33a16c. Read projections and append writes use real PostgreSQL;
no alternate in-memory observability implementation supplies the expectations.
"""

from __future__ import annotations

import importlib
import json
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID, uuid4

import pytest
import sqlalchemy as sa
from sqlalchemy import Engine
from workflow_platform.persistence import models as m

from . import test_persistence as primitive
from .test_persistence import Product, Records

pytestmark = pytest.mark.integration
database = primitive.database
product = primitive.product
records = primitive.records
SECRET = "synthetic-observability-secret-709"


@dataclass
class ObservationFixture:
    """Keep synthetic row identities independent from the product read model."""

    engine: Engine
    rows: Records

    def service(self) -> Any:
        """Resolve the future service during execution, never import collection."""
        try:
            module = importlib.import_module(
                "workflow_platform.application.observability",
            )
        except ModuleNotFoundError as error:
            if error.name != "workflow_platform.application.observability":
                raise
            pytest.fail("T020 persisted observability service is absent", pytrace=False)
        return module.ObservabilityService(engine=self.engine, secret_values=(SECRET,))

    @property
    def run_id(self) -> UUID:
        """Return the scoped run identity."""
        return self.rows.id("runs")

    def append(
        self, service: Any, message: str, *, task: bool = True,
    ) -> dict[str, Any]:
        """Append equal-timestamp records to expose timestamp-cursor data loss."""
        result: dict[str, Any] = service.append_log(
            run_id=self.run_id, task_id=self.rows.id("tasks") if task else None,
            attempt_id=self.rows.id("attempts") if task else None,
            stream="stderr", message=message,
            timestamp=self.rows.rows["log_entries"]["timestamp"],
        )
        return result

    def logs(self) -> list[dict[str, Any]]:
        """Read raw persisted logs to verify redaction before storage."""
        with self.engine.connect() as observer:
            query = sa.select(m.log_entries).where(
                m.log_entries.c.run_id == self.run_id,
            ).order_by(m.log_entries.c.sequence)
            return [dict(row) for row in observer.execute(query).mappings()]


@pytest.fixture
def observation(
    database: Engine, product: Product, records: Records,
) -> ObservationFixture:
    """Use accepted migrated PostgreSQL fixtures, each with a separate run."""
    del product
    return ObservationFixture(database, records)


def test_F005_SW_002_F005_SW_014_append_cursor_survives_reconnect(
    observation: ObservationFixture,
) -> None:
    """F005-SW-002/014: no equal-time entries vanish or repeat on reconnect.

    @relation(F005-SW-002, scope=function, role=Test)
    @relation(F005-SW-014, scope=function, role=Test)
    """
    service = observation.service()
    for number in range(5):
        observation.append(service, f"entry-{number}")
    first = service.logs(run_id=observation.run_id, limit=2)
    assert len(first["records"]) == 2
    cursor = first["next_cursor"]
    assert isinstance(cursor, str) and cursor
    observation.append(observation.service(), "appended after disconnect")
    seen = list(first["records"])
    for _ in range(6):
        page = observation.service().logs(
            run_id=observation.run_id, after_cursor=cursor, limit=2,
        )
        assert len(page["records"]) <= 2
        seen.extend(page["records"])
        if not page["records"]:
            break
        assert page["next_cursor"] != cursor
        cursor = page["next_cursor"]
    persisted = observation.logs()
    assert [row["sequence"] for row in seen] == [row["sequence"] for row in persisted]
    assert [row["message"] for row in seen] == [row["message"] for row in persisted]
    assert len({row["id"] for row in seen}) == len(seen) == 7
    # A previous cursor always denotes the same append boundary.
    replay = observation.service().logs(
        run_id=observation.run_id, after_cursor=first["next_cursor"], limit=2,
    )
    assert replay["records"] == seen[2:4]


def test_F005_SW_014_default_and_maximum_pages_are_bounded(
    observation: ObservationFixture,
) -> None:
    """F005-SW-014: approved default50/max200 have exact continuation sets.

    @relation(F005-SW-014, scope=function, role=Test)
    """
    service = observation.service()
    for number in range(204):
        observation.append(service, f"bounded-{number}")
    default = service.logs(run_id=observation.run_id)
    assert len(default["records"]) == 50
    maximum = service.logs(run_id=observation.run_id, limit=200)
    assert len(maximum["records"]) == 200
    remainder = observation.service().logs(
        run_id=observation.run_id, limit=200, after_cursor=maximum["next_cursor"],
    )
    assert len(remainder["records"]) == 5
    all_records = maximum["records"] + remainder["records"]
    assert [row["sequence"] for row in all_records] == list(range(1, 206))


@pytest.mark.parametrize("limit", [0, -1, 201])
def test_F005_SW_014_invalid_page_limit_is_an_error(
    observation: ObservationFixture, limit: int,
) -> None:
    """F005-SW-014: invalid bounded requests do not return misleading success.

    @relation(F005-SW-014, scope=function, role=Test)
    """
    service = observation.service()
    with pytest.raises(ValueError):
        service.logs(run_id=observation.run_id, limit=limit)


def test_F005_SW_014_invalid_cursor_has_redacted_error(
    observation: ObservationFixture,
) -> None:
    """F005-SW-014: invalid opaque cursor reports an actionable domain failure.

    @relation(F005-SW-014, scope=function, role=Test)
    """
    service = observation.service()
    with pytest.raises(ValueError) as caught:
        service.logs(run_id=observation.run_id, after_cursor=f"invalid-{SECRET}")
    assert SECRET not in str(caught.value)
    assert "Traceback" not in str(caught.value)
    assert str(caught.value).strip(), "Error must describe the invalid cursor"


def test_F005_SW_014_task_filter_keeps_cursor_and_run_scope(
    observation: ObservationFixture,
) -> None:
    """F005-SW-014: task filtering cannot leak other tasks or another run.

    @relation(F005-SW-014, scope=function, role=Test)
    """
    service = observation.service()
    observation.append(service, "run diagnostic", task=False)
    observation.append(service, "selected task diagnostic")
    selected = service.logs(
        run_id=observation.run_id, task_id=observation.rows.id("tasks"), limit=1,
    )
    following = observation.service().logs(
        run_id=observation.run_id, task_id=observation.rows.id("tasks"),
        after_cursor=selected["next_cursor"], limit=1,
    )
    assert [row["message"] for row in following["records"]] == [
        "selected task diagnostic",
    ]
    assert all(row["task_id"] == str(observation.rows.id("tasks"))
               for row in selected["records"] + following["records"])
    other_run = uuid4()
    with observation.engine.begin() as connection:
        connection.execute(m.runs.insert().values({
            **observation.rows.rows["runs"], "id": other_run,
            "current_revision_id": None,
        }))
        connection.execute(m.log_entries.insert().values({
            **observation.rows.rows["log_entries"], "id": uuid4(),
            "run_id": other_run, "task_id": None, "attempt_id": None,
            "message": "other run only",
        }))
    other = observation.service().logs(run_id=other_run)
    assert [row["message"] for row in other["records"]] == ["other run only"]
    assert all(row["message"] != "other run only" for row in service.logs(
        run_id=observation.run_id,
    )["records"])


def test_F005_SW_002_concurrent_append_is_durable_and_strictly_ordered(
    observation: ObservationFixture,
) -> None:
    """F005-SW-002: concurrent appenders allocate unique persisted run cursors.

    @relation(F005-SW-002, scope=function, role=Test)
    """
    service = observation.service()
    with ThreadPoolExecutor(max_workers=4) as pool:
        rows = list(pool.map(
            lambda number: observation.append(service, f"concurrent-{number}"),
            range(12),
        ))
    assert len({row["sequence"] for row in rows}) == 12
    persisted = observation.logs()
    assert [row["sequence"] for row in persisted] == list(range(1, 14))
    page = observation.service().logs(run_id=observation.run_id)
    assert [row["sequence"] for row in page["records"]] == list(range(1, 14))
    assert {row["message"] for row in page["records"][1:]} == {
        f"concurrent-{number}" for number in range(12)
    }


@pytest.mark.parametrize(("run_state", "task_state", "attempt_state"), [
    ("RUNNING", "RETRY_WAIT", "TIMED_OUT"),
    ("FAILED", "FAILED", "FAILED"),
    ("CANCELLING", "RUNNING", "RUNNING"),
    ("CANCELLED", "CANCELLED", "CANCELLED"),
])
def test_F005_SW_002_F005_SW_003_F005_SW_014_persisted_status_projection(
    observation: ObservationFixture, run_state: str, task_state: str,
    attempt_state: str,
) -> None:
    """F005-SW-002/003/014: read model restores raw states and attempt chronology.

    @relation(F005-SW-002, scope=function, role=Test)
    @relation(F005-SW-003, scope=function, role=Test)
    @relation(F005-SW-014, scope=function, role=Test)
    """
    original = observation.service()
    original.get_run(run_id=observation.run_id)
    expected = observation.rows.rows["attempts"]
    finished: datetime | None = (
        expected["deadline_at"] if attempt_state != "RUNNING" else None
    )
    with observation.engine.begin() as connection:
        connection.execute(m.runs.update().where(
            m.runs.c.id == observation.run_id,
        ).values(state=run_state, state_version=2))
        connection.execute(m.tasks.update().where(
            m.tasks.c.id == observation.rows.id("tasks"),
        ).values(state=task_state))
        connection.execute(m.attempts.update().where(
            m.attempts.c.id == observation.rows.id("attempts"),
        ).values(state=attempt_state, finished_at=finished,
                 exit_detail={"code": "DEPENDENCY_UNAVAILABLE",
                              "message_key": "execution.dependency_unavailable"}))
    snapshot = observation.service().get_run(run_id=observation.run_id)
    assert snapshot["run_id"] == str(observation.run_id)
    assert snapshot["state"] == run_state and snapshot["state_version"] == 2
    task = next(row for row in snapshot["tasks"]
                if row["task_id"] == str(observation.rows.id("tasks")))
    attempt = next(row for row in snapshot["attempts"]
                   if row["attempt_id"] == str(observation.rows.id("attempts")))
    stage = next(row for row in snapshot["stages"] if row["stage_key"] == "prepare")
    assert task["state"] == task_state and stage["state"] == task_state
    assert attempt["state"] == attempt_state and attempt["number"] == 1
    for name in ("started_at", "deadline_at", "finished_at"):
        value = attempt[name]
        expected_time = finished if name == "finished_at" else expected[name]
        if expected_time is None:
            assert value is None
        else:
            assert datetime.fromisoformat(value) == expected_time
    assert attempt["exit_detail"]["code"] == "DEPENDENCY_UNAVAILABLE"
    assert snapshot["diagnostic_refs"], "Durable diagnostic log must be discoverable"


def test_F005_SW_003_F005_SW_014_logs_and_diagnostics_redact_configured_secrets(
    observation: ObservationFixture,
) -> None:
    """F005-SW-003/014: persisted logs and read errors retain safe diagnostics.

    @relation(F005-SW-003, scope=function, role=Test)
    @relation(F005-SW-014, scope=function, role=Test)
    """
    service = observation.service()
    observation.append(service, f"dependency failed; password={SECRET}; exit=7")
    raw = observation.logs()
    assert SECRET not in json.dumps(raw, default=str)
    assert "dependency failed" in raw[-1]["message"]
    assert "exit=7" in raw[-1]["message"]
    assert raw[-1]["message"] != "", "Redaction cannot erase all diagnostic context"
    snapshot = observation.service().get_run(run_id=observation.run_id)
    logs = observation.service().logs(run_id=observation.run_id)
    assert SECRET not in json.dumps({"snapshot": snapshot, "logs": logs}, default=str)
    assert "Traceback (most recent call last)" not in json.dumps(snapshot, default=str)
