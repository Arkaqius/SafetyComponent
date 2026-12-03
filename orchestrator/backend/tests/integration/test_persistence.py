"""Primitive PostgreSQL contracts; application workflow/services remain downstream.

Internal seams agreed in Mail 191/195. A missing product fails during fixture
execution, before any service is provisioned. GREEN uses real PostgreSQL and the
product Alembic upgrade, never metadata.create_all or a replacement in-memory DB.
"""

from __future__ import annotations

import hashlib
import importlib
import json
import re
from collections.abc import Iterator
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from threading import Barrier
from types import ModuleType
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fixtures.services import ServiceStack
from sqlalchemy import Connection, Engine, Table, event, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[2]


@dataclass(frozen=True)
class Product:
    """Keep the three real product modules together without replacement logic."""

    models: ModuleType
    session: ModuleType
    repositories: ModuleType


@pytest.fixture(scope="module")
def product() -> Product:
    """Delay missing-product errors until execution, preserving test collection."""
    return Product(
        importlib.import_module("workflow_platform.persistence.models"),
        importlib.import_module("workflow_platform.persistence.session"),
        importlib.import_module("workflow_platform.persistence.repositories"),
    )


@pytest.fixture(scope="module")
def database(
    product: Product, tmp_path_factory: pytest.TempPathFactory
) -> Iterator[Engine]:
    """Migrate an owned real PG database and clean up even on setup failure."""
    workspace = tmp_path_factory.mktemp("persistence")
    stack = ServiceStack(workspace / "services")
    try:
        with stack:
            engine: Engine = product.session.create_engine(stack.application_dsn)
            try:
                assert engine.dialect.name == "postgresql"
                configuration = Config(str(BACKEND / "alembic.ini"))
                configuration.set_main_option(
                    "script_location", str(BACKEND / "migrations")
                )
                with engine.begin() as connection:
                    configuration.attributes["connection"] = connection
                    command.upgrade(configuration, "head")
                yield engine
            finally:
                engine.dispose()
    finally:
        # ServiceStack redacts credentials and removes its temporary env files.
        evidence = (
            BACKEND.parents[1]
            / ".beads/evidence/sc-sk03f7656441e607a9bdf0/services"
        )
        evidence.mkdir(parents=True, exist_ok=True)
        (evidence / f"{stack.run_id}.json").write_text(
            json.dumps(stack.evidence, indent=2), encoding="utf-8"
        )


def _digest(value: object) -> str:
    return hashlib.sha256(
        json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


@dataclass
class Records:
    """Synthetic rows with independent IDs, not an application service fixture."""

    rows: dict[str, dict[str, Any]]

    def id(self, table: str) -> UUID:
        """Return this fixture's stable native UUID for a named row."""
        value = self.rows[table]["id"]
        assert isinstance(value, UUID)
        return value


@pytest.fixture
def records(product: Product, database: Engine) -> Records:
    """Seed each test independently using product tables and explicit snapshots."""
    names = (
        "projects",
        "runs",
        "revisions",
        "segments",
        "tasks",
        "attempts",
        "task_results",
        "log_entries",
        "artifacts",
        "evidence_manifests",
        "gate_evaluations",
        "reviews",
        "decisions",
        "outbox_events",
    )
    ids = {name: uuid4() for name in names}
    now = datetime.now(UTC)
    digest = _digest(str(ids["revisions"]))
    template = _digest("fixture-template")
    transition = str(uuid4())
    rows: dict[str, dict[str, Any]] = {
        "projects": dict(id=ids["projects"], name="fixture", created_at=now),
        "template_versions": dict(
            template_id="fixture",
            version_sha256=template,
            schema_version=1,
            display_name="Fixture",
            parameter_schema={},
            manifest={},
        ),
        "runs": dict(
            id=ids["runs"],
            project_id=ids["projects"],
            template_id="fixture",
            template_version=template,
            state="WAITING_REVIEW",
            current_revision_id=None,
            state_version=1,
            cancel_requested_at=None,
            created_at=now,
        ),
        "revisions": dict(
            id=ids["revisions"],
            run_id=ids["runs"],
            sequence=1,
            parent_revision_id=None,
            correction_decision_id=None,
            correction_instructions="",
            scope="Synthetic scope",
            parameters={},
            input_artifact_refs=[],
            input_binding_sha256=digest,
            tool_snapshot={},
            created_at=now,
        ),
        "segments": dict(
            id=ids["segments"],
            run_id=ids["runs"],
            revision_id=ids["revisions"],
            kind="work",
            transition_key=transition,
            prefect_flow_run_id=None,
            state="SUCCEEDED",
        ),
        "tasks": dict(
            id=ids["tasks"],
            revision_id=ids["revisions"],
            stage_key="prepare",
            task_key="prepare",
            state="RUNNING",
            completed_result_id=None,
            retry_policy={
                "total_attempts": 3,
                "retry_delay_seconds": 1,
                "timeout_seconds": 60,
            },
        ),
        "attempts": dict(
            id=ids["attempts"],
            task_id=ids["tasks"],
            number=1,
            state="RUNNING",
            started_at=now,
            deadline_at=now + timedelta(seconds=60),
            finished_at=None,
            fencing_token=1,
            lease_until=now - timedelta(seconds=1),
            exit_detail=None,
        ),
        "task_results": dict(
            id=ids["task_results"],
            task_id=ids["tasks"],
            attempt_id=ids["attempts"],
            contract_version="1",
            status="SUCCEEDED",
            structured_data={"fixture": True},
            artifact_ids=[],
            diagnostic_refs=[],
        ),
        "log_entries": dict(
            id=ids["log_entries"],
            run_id=ids["runs"],
            task_id=ids["tasks"],
            attempt_id=ids["attempts"],
            sequence=1,
            timestamp=now,
            stream="stdout",
            message="synthetic durable diagnostic",
        ),
        "artifacts": dict(
            id=ids["artifacts"],
            project_id=ids["projects"],
            run_id=ids["runs"],
            revision_id=ids["revisions"],
            task_id=ids["tasks"],
            output_slot="main",
            logical_key=_digest(
                [str(ids[key]) for key in ("projects", "runs", "revisions", "tasks")]
                + ["main"]
            ),
            sha256=_digest("synthetic bytes"),
            size_bytes=15,
            media_type="text/plain",
            type="fixture",
            tags=["fixture"],
            producer={"attempt_id": str(ids["attempts"])},
            object_key=str(ids["artifacts"]),
            publication_state="PUBLISHED",
        ),
        "evidence_manifests": dict(
            id=ids["evidence_manifests"],
            revision_id=ids["revisions"],
            binding_sha256=digest,
            canonicalization_version="1",
            template_version=template,
            input_binding={"sha256": digest},
            gate_definition_versions=[],
            artifact_refs=[],
            created_at=now,
        ),
        "gate_evaluations": dict(
            id=ids["gate_evaluations"],
            revision_id=ids["revisions"],
            gate_key="fixture",
            definition_sha256=_digest("gate"),
            input_manifest_id=ids["evidence_manifests"],
            verdict="PASS",
            reason="fixture check",
            evidence_artifact_ids=[],
            created_at=now,
        ),
        "reviews": dict(
            id=ids["reviews"],
            revision_id=ids["revisions"],
            review_key="final",
            evidence_manifest_id=ids["evidence_manifests"],
            binding_sha256=digest,
            version=1,
            state="pending",
            created_at=now,
        ),
        "decisions": dict(
            id=ids["decisions"],
            review_id=ids["reviews"],
            outcome="APPROVE",
            actor_id=uuid4(),
            decided_at=now,
            reason="Inspected fixture",
            binding_sha256=digest,
            request_key=uuid4(),
        ),
        "outbox_events": dict(
            id=ids["outbox_events"],
            transition_key=str(uuid4()),
            kind="finalize",
            payload_version=1,
            payload={"run_id": str(ids["runs"])},
            state="pending",
            lease_until=None,
            retry_at=None,
            delivery_reference=None,
        ),
    }
    with product.session.transaction(database) as connection:
        # Shared trusted template insertion is idempotent across independent seeds.
        templates = product.models.template_versions
        if connection.execute(select(templates)).first() is None:
            connection.execute(templates.insert().values(rows["template_versions"]))
        for name in (
            "projects",
            "runs",
            "revisions",
            "segments",
            "tasks",
            "attempts",
            "log_entries",
            "artifacts",
            "evidence_manifests",
            "gate_evaluations",
            "reviews",
        ):
            connection.execute(
                getattr(product.models, name).insert().values(rows[name])
            )
        connection.execute(
            update(product.models.runs)
            .where(product.models.runs.c.id == ids["runs"])
            .values(current_revision_id=ids["revisions"])
        )
    return Records(rows)


def _read(connection: Connection, table: Table, identity: UUID) -> dict[str, Any]:
    return dict(
        connection.execute(select(table).where(table.c.id == identity)).mappings().one()
    )


@pytest.mark.parametrize(
    "name",
    [
        "revisions",
        "segments",
        "tasks",
        "attempts",
        "artifacts",
        "evidence_manifests",
        "gate_evaluations",
        "reviews",
        "decisions",
        "outbox_events",
    ],
)
def test_F005_SW_006_F005_SW_011_unique_logical_keys(
    product: Product, database: Engine, records: Records, name: str
) -> None:
    """F005-SW-006/F005-SW-011: another UUID cannot bypass a logical key.

    @relation(F005-SW-006, scope=function, role=Test)
    @relation(F005-SW-011, scope=function, role=Test)
    """
    table = getattr(product.models, name)
    original = records.rows[name]
    if name in {"decisions", "outbox_events"}:
        with product.session.transaction(database) as connection:
            connection.execute(table.insert().values(original))
    duplicate = {**original, "id": uuid4()}
    if name == "decisions":
        duplicate["request_key"] = uuid4()
    with pytest.raises(IntegrityError):
        with product.session.transaction(database) as connection:
            connection.execute(table.insert().values(duplicate))
    with database.connect() as connection:
        assert _read(connection, table, original["id"]) == original


@pytest.mark.parametrize(
    ("name", "changes"),
    [
        ("revisions", {"sequence": 2}),
        ("tasks", {"task_key": "independent"}),
        ("attempts", {"number": 2, "fencing_token": 2}),
        ("reviews", {"review_key": "independent"}),
        ("segments", {"transition_key": "independent"}),
        ("outbox_events", {"transition_key": "independent"}),
    ],
)
def test_F005_SW_006_F005_SW_011_distinct_keys(
    product: Product,
    database: Engine,
    records: Records,
    name: str,
    changes: dict[str, Any],
) -> None:
    """F005-SW-006/F005-SW-011: uniqueness does not prohibit distinct work.

    @relation(F005-SW-006, scope=function, role=Test)
    @relation(F005-SW-011, scope=function, role=Test)
    """
    table = getattr(product.models, name)
    row = {**records.rows[name], "id": uuid4(), **changes}
    with product.session.transaction(database) as connection:
        connection.execute(table.insert().values(row))
    with database.connect() as connection:
        assert _read(connection, table, row["id"]) == row


def test_F005_SW_006_new_output_slot_has_a_distinct_key(
    product: Product,
    database: Engine,
    records: Records,
) -> None:
    """F005-SW-006: retries deduplicate, but different output slots remain distinct.

    @relation(F005-SW-006, scope=function, role=Test)
    """
    artifact = records.rows["artifacts"]
    second = {**artifact, "id": uuid4(), "output_slot": "diagnostics"}
    second["logical_key"] = _digest(
        [str(second[key]) for key in ("project_id", "run_id", "revision_id", "task_id")]
        + ["diagnostics"]
    )
    second["object_key"] = str(second["id"])
    with product.session.transaction(database) as connection:
        connection.execute(product.models.artifacts.insert().values(second))
    with database.connect() as connection:
        assert _read(connection, product.models.artifacts, artifact["id"]) == artifact
        assert _read(connection, product.models.artifacts, second["id"]) == second


@pytest.mark.parametrize(
    ("name", "field", "replacement"),
    [
        ("revisions", "scope", "rewritten history"),
        ("evidence_manifests", "artifact_refs", [{"id": "forged"}]),
        ("gate_evaluations", "reason", "changed gate"),
        ("decisions", "reason", "changed audit"),
        ("task_results", "structured_data", {"forged": True}),
        ("artifacts", "sha256", "0" * 64),
        ("artifacts", "tags", ["changed"]),
    ],
)
def test_F005_SW_005_F005_SW_010_F005_SW_013_append_only_snapshots(
    product: Product,
    database: Engine,
    records: Records,
    name: str,
    field: str,
    replacement: object,
) -> None:
    """F005-SW-005/010/013: rejected mutation leaves the snapshot unchanged.

    @relation(F005-SW-005, scope=function, role=Test)
    @relation(F005-SW-010, scope=function, role=Test)
    @relation(F005-SW-013, scope=function, role=Test)
    """
    table = getattr(product.models, name)
    if name in {"decisions", "task_results"}:
        with product.session.transaction(database) as connection:
            connection.execute(table.insert().values(records.rows[name]))
    with database.connect() as connection:
        before = _read(connection, table, records.id(name))
    with pytest.raises(DBAPIError):
        with product.session.transaction(database) as connection:
            connection.execute(
                update(table)
                .where(table.c.id == records.id(name))
                .values({field: replacement})
            )
    with database.connect() as connection:
        assert _read(connection, table, records.id(name)) == before


@pytest.mark.parametrize("interrupt", [True, False])
@pytest.mark.parametrize("correction", [True, False])
def test_F005_SW_010_F005_SW_011_F005_SW_013_atomic_decision_outbox(
    product: Product,
    database: Engine,
    records: Records,
    interrupt: bool,
    correction: bool,
) -> None:
    """F005-SW-010/011/013: primitive commit/rollback has no partial audit/outbox.

    @relation(F005-SW-010, scope=function, role=Test)
    @relation(F005-SW-011, scope=function, role=Test)
    @relation(F005-SW-013, scope=function, role=Test)
    """
    models = product.models
    decision = {**records.rows["decisions"]}
    revision = {
        **records.rows["revisions"],
        "id": uuid4(),
        "sequence": 2,
        "parent_revision_id": records.id("revisions"),
        "correction_decision_id": decision["id"],
        "correction_instructions": "Inspect again",
        "input_binding_sha256": _digest("corrected inputs"),
    }
    if correction:
        decision["outcome"] = "REQUEST_CORRECTIONS"
    key = uuid4()
    fingerprint = _digest({"outcome": decision["outcome"]})

    class Interrupted(RuntimeError):
        """Inject termination before the primitive transaction can commit."""

    try:
        with product.session.transaction(database) as connection:
            product.repositories.lock_transition_rows(
                connection,
                run_id=records.id("runs"),
                revision_id=records.id("revisions"),
                review_id=records.id("reviews"),
                expected_state="WAITING_REVIEW",
                expected_version=1,
                expected_binding_sha256=decision["binding_sha256"],
            )
            connection.execute(models.decisions.insert().values(decision))
            connection.execute(
                update(models.reviews)
                .where(models.reviews.c.id == records.id("reviews"))
                .values(state="decided")
            )
            if correction:
                connection.execute(models.revisions.insert().values(revision))
            if interrupt:
                raise Interrupted
            connection.execute(
                models.outbox_events.insert().values(records.rows["outbox_events"])
            )
            product.repositories.record_idempotency(
                connection,
                principal_id=decision["actor_id"],
                operation="decision",
                key=key,
                request_sha256=fingerprint,
                result_reference=decision["id"],
            )
    except Interrupted:
        pass
    with database.connect() as connection:
        for name, identity in (
            ("decisions", decision["id"]),
            ("outbox_events", records.id("outbox_events")),
        ):
            table = getattr(models, name)
            count = connection.execute(
                select(table).where(table.c.id == identity)
            ).all()
            assert len(count) == (0 if interrupt else 1)
        assert _read(connection, models.reviews, records.id("reviews"))["state"] == (
            "pending" if interrupt else "decided"
        )
        assert product.repositories.lookup_idempotency(
            connection,
            principal_id=decision["actor_id"],
            operation="decision",
            key=key,
            request_sha256=fingerprint,
        ) == (None if interrupt else decision["id"])
        linked = (
            connection.execute(
                select(models.revisions).where(models.revisions.c.id == revision["id"])
            )
            .mappings()
            .all()
        )
        assert len(linked) == (1 if correction and not interrupt else 0)
        if linked:
            assert linked[0]["correction_decision_id"] == decision["id"]
        assert (
            _read(connection, models.revisions, records.id("revisions"))
            == (records.rows["revisions"])
        )


def test_F005_SW_011_idempotency_fingerprint_and_principal_scope(
    product: Product,
    database: Engine,
) -> None:
    """F005-SW-011: replay survives reconnect; changed input cannot reuse a key.

    @relation(F005-SW-011, scope=function, role=Test)
    """
    principal, key, result = uuid4(), uuid4(), uuid4()
    request = {"outcome": "APPROVE", "reason": "inspected"}
    fingerprint = _digest(request)
    arguments = dict(
        principal_id=principal,
        operation="decision",
        key=key,
        request_sha256=fingerprint,
    )
    with product.session.transaction(database) as connection:
        assert product.repositories.lookup_idempotency(connection, **arguments) is None
        product.repositories.record_idempotency(
            connection, **arguments, result_reference=result
        )
    database.dispose()
    with product.session.transaction(database) as connection:
        assert (
            product.repositories.lookup_idempotency(connection, **arguments) == result
        )
        reordered = _digest({"reason": "inspected", "outcome": "APPROVE"})
        assert (
            product.repositories.lookup_idempotency(
                connection, **{**arguments, "request_sha256": reordered}
            )
            == result
        )
        for changed in ({"principal_id": uuid4()}, {"operation": "cancel"}):
            assert (
                product.repositories.lookup_idempotency(
                    connection, **{**arguments, **changed}
                )
                is None
            )
    with pytest.raises(product.repositories.PersistenceConflict):
        with product.session.transaction(database) as connection:
            product.repositories.lookup_idempotency(
                connection, **{**arguments, "request_sha256": _digest("REJECT")}
            )
    with pytest.raises((IntegrityError, product.repositories.PersistenceConflict)):
        with product.session.transaction(database) as connection:
            product.repositories.record_idempotency(
                connection, **arguments, result_reference=uuid4()
            )


def test_F005_SW_011_database_enforces_idempotency_scope_key(
    product: Product,
    database: Engine,
) -> None:
    """F005-SW-011: database constraint protects records beyond helper validation.

    @relation(F005-SW-011, scope=function, role=Test)
    """
    table = product.models.idempotency_records
    original = dict(
        principal_id=uuid4(),
        operation="decision",
        key=uuid4(),
        request_sha256=_digest("request"),
        result_reference=uuid4(),
        created_at=datetime.now(UTC),
    )
    with product.session.transaction(database) as connection:
        connection.execute(table.insert().values(original))
    with pytest.raises(IntegrityError):
        with product.session.transaction(database) as connection:
            connection.execute(
                table.insert().values({**original, "result_reference": uuid4()})
            )
    for changed in ({"principal_id": uuid4()}, {"operation": "cancel"}):
        with product.session.transaction(database) as connection:
            connection.execute(table.insert().values({**original, **changed}))
    with database.connect() as connection:
        records = (
            connection.execute(select(table).where(table.c.key == original["key"]))
            .mappings()
            .all()
        )
        assert len(records) == 3
        assert len({(row["principal_id"], row["operation"]) for row in records}) == 3
        assert {row["result_reference"] for row in records} == {
            original["result_reference"]
        }


def test_F005_SW_011_competing_connections_accept_one_decision(
    product: Product,
    database: Engine,
    records: Records,
) -> None:
    """F005-SW-011: independent PostgreSQL commits cannot both win review uniqueness.

    @relation(F005-SW-011, scope=function, role=Test)
    """
    rendezvous = Barrier(2, timeout=15)

    def submit(outcome: str) -> str:
        row = {
            **records.rows["decisions"],
            "id": uuid4(),
            "request_key": uuid4(),
            "outcome": outcome,
        }
        try:
            with product.session.transaction(database) as connection:
                rendezvous.wait()
                connection.execute(product.models.decisions.insert().values(row))
            return "accepted"
        except IntegrityError:
            return "conflict"

    with ThreadPoolExecutor(max_workers=2) as executor:
        futures = [
            executor.submit(submit, outcome) for outcome in ("APPROVE", "REJECT")
        ]
        assert sorted(future.result(timeout=30) for future in futures) == (
            ["accepted", "conflict"]
        )
    with database.connect() as connection:
        rows = connection.execute(
            select(product.models.decisions).where(
                product.models.decisions.c.review_id == records.id("reviews")
            )
        ).all()
        assert len(rows) == 1


def test_F005_SW_011_lock_order_and_stale_guards(
    product: Product,
    database: Engine,
    records: Records,
) -> None:
    """F005-SW-011: real locking follows root order and stale guards refuse mutation.

    @relation(F005-SW-011, scope=function, role=Test)
    """
    statements: list[str] = []

    def capture(
        conn: Any,
        cursor: Any,
        statement: str,
        parameters: Any,
        context: Any,
        executemany: bool,
    ) -> None:
        if "FOR UPDATE" in statement.upper() and "NOWAIT" not in statement.upper():
            statements.append(statement.lower())

    arguments = dict(
        run_id=records.id("runs"),
        revision_id=records.id("revisions"),
        review_id=records.id("reviews"),
        task_id=records.id("tasks"),
        publication_id=records.id("artifacts"),
        expected_state="WAITING_REVIEW",
        expected_version=1,
        expected_binding_sha256=records.rows["reviews"]["binding_sha256"],
    )
    event.listen(database, "before_cursor_execute", capture)
    try:
        with product.session.transaction(database) as connection:
            product.repositories.lock_transition_rows(connection, **arguments)
            for name in ("runs", "revisions", "reviews", "tasks", "artifacts"):
                table = getattr(product.models, name)
                # NOWAIT is a deterministic conflicting connection probe, not
                # a product latency/performance requirement.
                with pytest.raises(DBAPIError):
                    with product.session.transaction(database) as contender:
                        contender.execute(
                            select(table)
                            .where(table.c.id == records.id(name))
                            .with_for_update(nowait=True)
                        )
    finally:
        event.remove(database, "before_cursor_execute", capture)
    # Separate SELECT FOR UPDATEs make the lock ordering observable without
    # assuming the planner's row-lock order for a joined SELECT.
    locked = [
        next(
            (
                name
                for name in ("runs", "revisions", "reviews", "tasks", "artifacts")
                if re.search(rf"\bfrom\s+(?:\w+\.)?\"?{name}\b", statement)
            ),
            "",
        )
        for statement in statements
    ]
    assert locked == ["runs", "revisions", "reviews", "tasks", "artifacts"]
    for changed in (
        {"expected_state": "RUNNING"},
        {"expected_version": 0},
        {"expected_binding_sha256": "0" * 64},
    ):
        with pytest.raises(product.repositories.PersistenceConflict):
            with product.session.transaction(database) as connection:
                product.repositories.lock_transition_rows(
                    connection, **{**arguments, **changed}
                )
    with database.connect() as connection:
        assert (
            _read(connection, product.models.reviews, records.id("reviews"))
            == (records.rows["reviews"])
        )


def test_F005_SW_002_stale_fence_cannot_finalize(
    product: Product,
    database: Engine,
    records: Records,
) -> None:
    """F005-SW-002: replaced lease denies old worker; current worker can commit once.

    @relation(F005-SW-002, scope=function, role=Test)
    """
    repositories = product.repositories
    with product.session.transaction(database) as connection:
        connection.execute(
            update(product.models.runs)
            .where(product.models.runs.c.id == records.id("runs"))
            .values(state="RUNNING")
        )
        token = repositories.replace_task_lease(
            connection,
            task_id=records.id("tasks"),
            lease_until=datetime.now(UTC) + timedelta(seconds=60),
        )
    assert token > records.rows["attempts"]["fencing_token"]
    result_id = records.id("task_results")
    arguments = dict(
        task_id=records.id("tasks"),
        attempt_id=records.id("attempts"),
        result_id=result_id,
        result=records.rows["task_results"],
    )
    with pytest.raises(repositories.PersistenceConflict):
        with product.session.transaction(database) as connection:
            repositories.finalize_task_result(
                connection, **arguments, expected_fencing_token=1
            )
    with database.connect() as connection:
        assert (
            _read(connection, product.models.tasks, records.id("tasks"))[
                "completed_result_id"
            ]
            is None
        )
        assert (
            connection.execute(
                select(product.models.task_results).where(
                    product.models.task_results.c.id == result_id
                )
            ).first()
            is None
        )
    with product.session.transaction(database) as connection:
        assert (
            repositories.finalize_task_result(
                connection, **arguments, expected_fencing_token=token
            )
            == result_id
        )
    with database.connect() as connection:
        task = _read(connection, product.models.tasks, records.id("tasks"))
        assert task["state"] == "SUCCEEDED"
        assert task["completed_result_id"] == result_id


def test_F005_SW_002_F005_SW_020_reconnect_history(
    product: Product,
    database: Engine,
    records: Records,
) -> None:
    """F005-SW-002/F005-SW-020: reopen preserves completed and pending identities.

    @relation(F005-SW-002, scope=function, role=Test)
    @relation(F005-SW-020, scope=function, role=Test)
    """
    models = product.models
    with product.session.transaction(database) as connection:
        connection.execute(
            models.task_results.insert().values(records.rows["task_results"])
        )
        connection.execute(
            update(models.tasks)
            .where(models.tasks.c.id == records.id("tasks"))
            .values(state="SUCCEEDED", completed_result_id=records.id("task_results"))
        )
        connection.execute(
            update(models.attempts)
            .where(models.attempts.c.id == records.id("attempts"))
            .values(state="SUCCEEDED", finished_at=datetime.now(UTC))
        )
    names = ("tasks", "attempts", "task_results", "log_entries", "reviews")
    with database.connect() as connection:
        before = {
            name: _read(connection, getattr(models, name), records.id(name))
            for name in names
        }
    database.dispose()
    with database.connect() as connection:
        after = {
            name: _read(connection, getattr(models, name), records.id(name))
            for name in names
        }
        assert after == before
        assert after["reviews"]["state"] == "pending"
        assert after["log_entries"]["sequence"] == 1
        assert after["attempts"]["number"] == 1
        assert after["tasks"]["completed_result_id"] == records.id("task_results")
        attempts = connection.execute(
            select(models.attempts).where(
                models.attempts.c.task_id == records.id("tasks")
            )
        ).all()
        assert len(attempts) == 1
