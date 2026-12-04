"""T012 submission contracts on isolated PostgreSQL, with fixture artifact lookup.

Mail237/242 define minimal seams. This slice proves atomic outbox visibility and
no stage execution in submit; actual dispatch and persisted artifact lookup are
later work. No gate/decision authorization or deployed-system PASS is implied.
"""

import copy
import hashlib
import importlib
import json
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from types import ModuleType
from typing import Any
from uuid import UUID, uuid4

import pytest
from alembic import command
from alembic.config import Config
from fixtures.services import ServiceStack
from sqlalchemy import Connection, Engine, event, func, select

from workflow_platform.domain.bindings import InputBinding
from workflow_platform.domain.models import Sha256, TemplateIdentity
from workflow_platform.persistence import models as m
from workflow_platform.persistence.session import create_engine

pytestmark = pytest.mark.integration
BACKEND = Path(__file__).resolve().parents[2]
EVIDENCE = BACKEND.parents[1] / ".beads/evidence/sc-sk5d4acb5a8adabf984025"


@dataclass
class TrustedTemplate:
    """Provide trusted declarations and code sentinels, never submission logic."""

    identity: TemplateIdentity
    parameter_schema: dict[str, Any]
    manifest: dict[str, Any]
    stage_callables: tuple[Callable[[], None], ...]


def declaration(version: str = "1", *, mode: str = "review") -> TrustedTemplate:
    """Describe a finite trusted workflow whose stages must not run in submit."""
    def stage() -> None:
        pytest.fail("F005-SW-001: submit executed a stage instead of queuing work")

    return TrustedTemplate(
        TemplateIdentity("fixture", Sha256(version * 64), Sha256("a" * 64)),
        {"type": "object", "additionalProperties": False,
         "required": ["mode", "count"], "properties": {
             "mode": {"type": "string", "enum": [mode]},
             "count": {"type": "integer", "minimum": 1},
             "labels": {"type": "array", "items": {"type": "string"}},
         }},
        {"schema_version": 1, "display_name": "Fixture", "stages": [{
            "stage_key": "prepare", "task_key": "agent", "adapter_kind": "agent",
            "inputs": [], "output_slots": [], "retry_policy": {
                "total_attempts": 1, "retry_delay_seconds": 0, "timeout_seconds": 10,
            },
        }], "gate_definitions": [
            {"gate_key": "check", "definition_sha256": version * 64},
        ], "review_points": [{"review_key": "final", "gate_keys": ["check"]}]},
        (stage,),
    )


def product_module(name: str) -> ModuleType:
    """Fail inside the test when the agreed product operation is unavailable."""
    try:
        return importlib.import_module(f"workflow_platform.{name}")
    except ModuleNotFoundError as error:
        pytest.fail(
            f"F005-SW-001/012: durable registered run submission is unavailable "
            f"because product module {error.name} is absent", pytrace=False,
        )


@dataclass
class ArtifactFixture:
    """Implement only declared catalog queries; persisted lookup belongs to T053."""

    records: dict[UUID, dict[str, Any]] = field(default_factory=dict)
    calls: list[UUID] = field(default_factory=list)

    def lookup(self, identity: UUID) -> dict[str, Any] | None:
        """Return detached synthetic catalog metadata or explicit absence."""
        self.calls.append(identity)
        return copy.deepcopy(self.records.get(identity))


@pytest.fixture(scope="module")
def database(tmp_path_factory: pytest.TempPathFactory) -> Iterator[Engine]:
    """Migrate actual owned PostgreSQL and retain redacted cleanup evidence."""
    stack = ServiceStack(tmp_path_factory.mktemp("runs") / "services")
    try:
        with stack:
            engine = create_engine(stack.application_dsn)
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
        EVIDENCE.mkdir(parents=True, exist_ok=True)
        (EVIDENCE / "services.json").write_text(
            json.dumps(stack.evidence, indent=2), encoding="utf-8"
        )


@dataclass
class SubmissionFixture:
    """Keep synthetic inputs separate from the real service under test."""

    engine: Engine
    projects: tuple[UUID, UUID]
    artifacts: ArtifactFixture
    tools: dict[str, Any]

    def command(self, project: UUID | None = None) -> dict[str, Any]:
        """Create the approved request fields without executable client input."""
        return {
            "project_id": str(project or self.projects[0]), "template_id": "fixture",
            "template_version": "1" * 64, "scope": "Declared fixture scope",
            "parameters": {"mode": "review", "count": 1, "labels": ["original"]},
            "input_artifact_refs": [],
        }

    def service(self) -> tuple[Any, Any]:
        """Construct real product seams during test execution, never collection."""
        registry_module = product_module("workflows.registry")
        runs_module = product_module("application.runs")
        for module, attribute in (
            (registry_module, "WorkflowRegistry"), (runs_module, "RunService"),
            (runs_module, "ArtifactQuery"),
        ):
            if not hasattr(module, attribute):
                pytest.fail(f"F005-SW-001: {module.__name__}.{attribute} is absent")
        assert callable(getattr(runs_module.ArtifactQuery, "lookup", None))
        registry = registry_module.WorkflowRegistry()
        registry.register(declaration())
        return runs_module.RunService(
            self.engine, registry, self.artifacts, self.tools,
        ), registry


@pytest.fixture
def submission(database: Engine) -> SubmissionFixture:
    """Seed independent projects; accepted product tables enforce ownership."""
    projects = (uuid4(), uuid4())
    with database.begin() as connection:
        connection.execute(m.projects.insert(), [
            {"id": identity, "name": name, "created_at": datetime.now(UTC)}
            for identity, name in zip(projects, ("A", "B"), strict=True)
        ])
    return SubmissionFixture(database, projects, ArtifactFixture(), {
        "runtime": {"profile": "fixture", "configuration_revision": "1",
                    "version": "fixture-1"}, "skills": [],
    })


def counts(engine: Engine) -> tuple[int, int, int]:
    """Observe committed business rows through a separate real connection."""
    with engine.connect() as observer:
        values = tuple(int(observer.execute(
            select(func.count()).select_from(table)
        ).scalar_one())
                       for table in (m.runs, m.revisions, m.outbox_events))
    return values[0], values[1], values[2]


def stored(engine: Engine, result: dict[str, Any]) -> tuple[dict[str, Any], ...]:
    """Read the durable returned lineage, independently of response objects."""
    with engine.connect() as observer:
        run = dict(observer.execute(select(m.runs).where(
            m.runs.c.id == UUID(str(result["run_id"]))
        )).mappings().one())
        revision = dict(observer.execute(select(m.revisions).where(
            m.revisions.c.id == UUID(str(result["revision_id"]))
        )).mappings().one())
        events = [dict(row) for row in observer.execute(select(m.outbox_events))
                  .mappings() if str(row["payload"].get("run_id")) == str(run["id"])]
    assert len(events) == 1, "Submission must create one correlated initial event"
    assert revision["run_id"] == run["id"]
    assert run["current_revision_id"] == revision["id"]
    return run, revision, events[0]


def test_F005_SW_001_commits_before_outbox_becomes_visible(
    submission: SubmissionFixture,
) -> None:
    """F005-SW-001 exposes the snapshot and initial outbox only after one commit.

    @relation(F005-SW-001, scope=function, role=Test)
    """
    service, _ = submission.service()
    before = counts(submission.engine)
    checkpoints: list[tuple[int, int, int]] = []

    def before_commit(connection: Connection) -> None:
        checkpoints.append(counts(submission.engine))
        assert tuple(int(connection.execute(
            select(func.count()).select_from(table)
        ).scalar_one())
                     for table in (m.runs, m.revisions, m.outbox_events)) == (
                         before[0] + 1, before[1] + 1, before[2] + 1,
                     )

    event.listen(submission.engine, "commit", before_commit)
    try:
        result = service.submit(submission.command())
    finally:
        event.remove(submission.engine, "commit", before_commit)
    assert checkpoints == [before], "No intermediate acceptance commit is permitted"
    assert counts(submission.engine) == tuple(value + 1 for value in before)
    run, revision, outbox = stored(submission.engine, result)
    assert run["state"] == result["state"] == "QUEUED"
    assert run["state_version"] == result["state_version"]
    assert revision["scope"] == "Declared fixture scope"
    assert revision["input_binding_sha256"] == result["input_binding_sha256"]
    assert outbox["payload"]["template_version"] == "1" * 64
    assert outbox["payload"]["revision_id"] == str(revision["id"])
    assert outbox["delivery_reference"] is None


@pytest.mark.parametrize("boundary", ["outbox_insert", "commit"])
def test_F005_SW_001_submission_failure_rolls_back_all_rows(
    submission: SubmissionFixture, boundary: str,
) -> None:
    """F005-SW-001 leaves no accepted run or dispatchable event on DB failure.

    @relation(F005-SW-001, scope=function, role=Test)
    """
    service, _ = submission.service()
    before = counts(submission.engine)
    reached: list[str] = []

    def inject_commit(connection: Connection) -> None:
        reached.append("commit")
        raise RuntimeError("fixture: interrupted acceptance commit")

    def inject_insert(
        connection: Connection, clause: Any, multiparams: Any,
        params: Any, execution_options: Any,
    ) -> None:
        if getattr(getattr(clause, "table", None), "name", None) == "outbox_events":
            reached.append("outbox_insert")
            raise RuntimeError("fixture: interrupted outbox insert")

    name = "commit" if boundary == "commit" else "before_execute"
    hook: Callable[..., None] = inject_commit if boundary == "commit" else inject_insert
    event.listen(submission.engine, name, hook)
    try:
        with pytest.raises(RuntimeError, match="fixture: interrupted"):
            service.submit(submission.command())
    finally:
        event.remove(submission.engine, name, hook)
    assert reached == [boundary]
    assert counts(submission.engine) == before


@pytest.mark.parametrize("change", [
    "missing_project", "absent_project", "missing_scope", "blank_scope",
    "unknown_template", "unavailable_version", "invalid_parameters",
])
def test_F005_SW_001_invalid_submission_creates_no_outbox(
    submission: SubmissionFixture, change: str,
) -> None:
    """F005-SW-001 refuses invalid identity, scope, version and schema inputs.

    @relation(F005-SW-001, scope=function, role=Test)
    """
    service, _ = submission.service()
    request = submission.command()
    if change == "missing_project":
        del request["project_id"]
    elif change == "absent_project":
        request["project_id"] = str(uuid4())
    elif change == "missing_scope":
        del request["scope"]
    elif change == "blank_scope":
        request["scope"] = " \t"
    elif change == "unknown_template":
        request["template_id"] = "not-registered"
    elif change == "unavailable_version":
        request["template_version"] = "9" * 64
    else:
        request["parameters"]["count"] = 0
    before = counts(submission.engine)
    with pytest.raises((ValueError, RuntimeError)) as caught:
        service.submit(request)
    if change == "unavailable_version":
        assert getattr(caught.value, "code", None) == "VERSION_UNAVAILABLE"
    assert counts(submission.engine) == before


@pytest.mark.parametrize("condition", [
    "published", "missing", "wrong_project", "digest_mismatch", "reserved",
])
def test_F005_SW_001_artifact_reference_validation(
    submission: SubmissionFixture, condition: str,
) -> None:
    """F005-SW-001 accepts only published same-project matching input artifacts.

    @relation(F005-SW-001, scope=function, role=Test)
    """
    service, _ = submission.service()
    identity = uuid4()
    request = submission.command()
    request["input_artifact_refs"] = [{
        "id": str(identity), "sha256": "b" * 64, "size_bytes": 12,
    }]
    if condition != "missing":
        submission.artifacts.records[identity] = {
            "id": identity, "project_id": submission.projects[
                1 if condition == "wrong_project" else 0
            ], "sha256": ("c" if condition == "digest_mismatch" else "b") * 64,
            "size_bytes": 12,
            "publication_state": "RESERVED" if condition == "reserved" else "PUBLISHED",
        }
    before = counts(submission.engine)
    if condition == "published":
        result = service.submit(request)
        _, revision, _ = stored(submission.engine, result)
        assert revision["input_artifact_refs"] == request["input_artifact_refs"]
    else:
        with pytest.raises((ValueError, RuntimeError)):
            service.submit(request)
        assert counts(submission.engine) == before
    assert identity in submission.artifacts.calls, "Submission must consult the catalog"


def test_F005_SW_001_F005_SW_012_two_projects_keep_immutable_pinned_snapshots(
    submission: SubmissionFixture,
) -> None:
    """F005-SW-001/F005-SW-012 retain complete original bindings after new versions.

    @relation(F005-SW-001, scope=function, role=Test)
    @relation(F005-SW-012, scope=function, role=Test)
    """
    service, registry = submission.service()
    request = submission.command()
    original = copy.deepcopy(request)
    tools = copy.deepcopy(submission.tools)
    first = service.submit(request)
    expected_rows = stored(submission.engine, first)
    registry.register(declaration("2", mode="new"))
    request["parameters"]["labels"].append("caller-change")
    request["scope"] = "caller-changed scope"
    submission.tools["runtime"]["configuration_revision"] = "changed"
    second_request = submission.command(submission.projects[1])
    second = service.submit(second_request)
    third_request = submission.command()
    third_request["template_version"] = "2" * 64
    third_request["parameters"]["mode"] = "new"
    third = service.submit(third_request)
    assert len({first["run_id"], second["run_id"], third["run_id"]}) == 3
    actual_rows = stored(submission.engine, first)
    assert actual_rows == expected_rows
    run, revision, _ = actual_rows
    assert run["project_id"] == submission.projects[0]
    assert run["template_version"] == "1" * 64
    assert revision["scope"] == original["scope"]
    assert revision["parameters"] == original["parameters"]
    assert revision["tool_snapshot"] == tools
    expected_binding = InputBinding.from_mapping({
        "canonicalization_version": "1", "schema_version": 1,
        "revision_id": str(revision["id"]), "scope": original["scope"],
        "parameters": original["parameters"], "correction_instructions": "",
        "template": {"template_id": "fixture", "version_sha256": "1" * 64,
                     "package_lock_sha256": "a" * 64},
        "tool_snapshot": tools, "input_artifact_refs": [],
        "gate_definitions": declaration().manifest["gate_definitions"],
    })
    assert hashlib.sha256(expected_binding.canonical_bytes).hexdigest() == (
        revision["input_binding_sha256"]
    )
    second_run, _, _ = stored(submission.engine, second)
    third_run, third_revision, _ = stored(submission.engine, third)
    assert second_run["project_id"] == submission.projects[1]
    assert second_run["template_version"] == "1" * 64
    assert third_run["template_version"] == "2" * 64
    assert third_revision["input_binding_sha256"] != revision["input_binding_sha256"]
