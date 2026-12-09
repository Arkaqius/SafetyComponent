"""Deliver fenced outbox transitions and execute durable logical task checkpoints."""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any, Protocol
from uuid import UUID, uuid4, uuid5

import httpx
import sqlalchemy as sa
from prefect import Flow, flow
from sqlalchemy.engine import Connection, Engine

from workflow_platform.application.observability import ObservabilityService
from workflow_platform.domain.bindings import (
    EvidenceManifest,
    InputBinding,
    build_gate_input,
    seal_review_manifest,
)
from workflow_platform.domain.models import RetryPolicy
from workflow_platform.persistence import models as m
from workflow_platform.persistence.repositories import (
    PersistenceConflict,
    finalize_task_result,
    lock_transition_rows,
)
from workflow_platform.workflows.definitions import WorkflowTemplate
from workflow_platform.workflows.registry import VersionUnavailable, WorkflowRegistry

type BoundaryHandler = Callable[
    [Connection, dict[str, dict[str, Any]], dict[str, Any]], None]


@dataclass
class SegmentRuntime:
    """Provide trusted execution and checkpoint services at worker bootstrap."""

    dispatcher: Dispatcher
    registry: WorkflowRegistry
    task_runner: Callable[..., Any]
    boundary_handler: BoundaryHandler


def load_runtime(factory_path: str) -> SegmentRuntime:
    """Load only an installation-selected Python bootstrap, never workflow input."""
    from importlib import import_module

    module, separator, symbol = factory_path.partition(":")
    if not separator or not module or not symbol.isidentifier():
        raise ValueError("Trusted bootstrap must use module:function")
    factory = getattr(import_module(module), symbol)
    runtime = factory()
    if not isinstance(runtime, SegmentRuntime):
        raise ValueError("Trusted bootstrap must return SegmentRuntime")
    return runtime


def create_segment_flow(
    *, runtime_factory: str, template_id: str, template_version: str,
    segment_kind: str,
) -> Flow[[str], None]:
    """Build a finite Prefect deployment from an installation-controlled bootstrap.

    Only transition_key is a flow parameter. The package factory and exact pin
    belong to trusted deployment code and are reconstructed in each subprocess.

    @relation(F005-SW-002, scope=function, role=Implementation)
    @relation(F005-SW-020, scope=function, role=Implementation)
    """
    if segment_kind not in {"work", "finalize"}:
        raise ValueError("Unsupported finite segment kind")

    @flow(name=f"{template_id}-{segment_kind}", version=template_version,
          retries=0, persist_result=False)
    def segment(transition_key: str) -> None:
        """Resolve the retained package and run one durable application checkpoint."""
        runtime = load_runtime(runtime_factory)
        try:
            template = runtime.registry.resolve(template_id, template_version)
            with runtime.dispatcher.engine.connect() as connection:
                kind: str = connection.execute(sa.select(m.segments.c.kind).where(
                    m.segments.c.transition_key == transition_key)).scalar_one()
            if kind != segment_kind:
                raise PersistenceConflict("Deployment kind does not match transition")
            runtime.dispatcher.execute_segment(
                transition_key=transition_key, task_runner=runtime.task_runner,
                template=template, boundary_handler=runtime.boundary_handler)
        finally:
            runtime.dispatcher.engine.dispose()
            if isinstance(runtime.dispatcher.port, PrefectSubmissionPort):
                runtime.dispatcher.port.close()

    return segment


class Clock(Protocol):
    """Supply aware time for persisted dispatch ownership."""

    def now(self) -> datetime:
        """Return the current aware timestamp."""
        ...


class SubmissionPort(Protocol):
    """Resolve ambiguous remote acknowledgements before idempotent submission."""

    def find(self, *, submission_key: str) -> UUID | None:
        """Find an accepted remote run for the stable transition."""
        ...

    def submit(self, *, submission_key: str, payload: dict[str, Any]) -> UUID:
        """Submit a segment under its immutable transition identity."""
        ...


class PrefectSubmissionPort:
    """Use the configured OSS API and exact version-specific deployment IDs.

    @relation(F005-SW-020, scope=class, role=Implementation)
    @relation(F005-SW-011, scope=class, role=Implementation)
    """

    def __init__(
        self, *, api_url: str, deployments: Mapping[tuple[str, str, str], UUID],
        auth_string: str | None = None,
    ) -> None:
        """Receive trusted retained deployment bindings, never infer latest."""
        self.deployments = dict(deployments)
        auth = None
        if auth_string is not None:
            username, separator, password = auth_string.partition(":")
            if not separator:
                raise ValueError(
                    "Prefect authentication requires username and password")
            auth = httpx.BasicAuth(username, password)
        self._client = httpx.Client(base_url=api_url.rstrip("/") + "/",
                                    auth=auth, timeout=30)

    def close(self) -> None:
        """Release API connections owned by this adapter."""
        self._client.close()

    def find(self, *, submission_key: str) -> UUID | None:
        """Query Prefect's persisted idempotency key after uncertain delivery."""
        response = self._client.post("flow_runs/filter", json={
            "flow_runs": {"idempotency_key": {"any_": [submission_key]}}, "limit": 2,
        })
        response.raise_for_status()
        rows = response.json()
        if len(rows) > 1:
            raise PersistenceConflict("Multiple remote runs claim one transition")
        return UUID(rows[0]["id"]) if rows else None

    def submit(self, *, submission_key: str, payload: dict[str, Any]) -> UUID:
        """Submit only an available deployment with the exact pinned version."""
        key = (payload["template_id"], payload["template_version"],
               payload["segment_kind"])
        deployment_id = self.deployments.get(key)
        if deployment_id is None:
            raise VersionUnavailable()
        deployment = self._client.get(f"deployments/{deployment_id}")
        if deployment.status_code == 404:
            raise VersionUnavailable()
        deployment.raise_for_status()
        if deployment.json()["version"] != payload["template_version"]:
            raise VersionUnavailable()
        response = self._client.post(
            f"deployments/{deployment_id}/create_flow_run", json={
                "idempotency_key": submission_key,
                "parameters": {"transition_key": submission_key},
            })
        response.raise_for_status()
        return UUID(response.json()["id"])


class _Clock:
    def now(self) -> datetime:
        return datetime.now(UTC)


def _noop(boundary: str) -> None:
    del boundary


def _task_rows(connection: Connection, task_id: UUID) -> dict[str, dict[str, Any]]:
    lineage = connection.execute(sa.select(m.revisions.c.run_id,
        m.tasks.c.revision_id).join(m.tasks,
            m.tasks.c.revision_id == m.revisions.c.id).where(
                m.tasks.c.id == task_id)).one_or_none()
    if lineage is None:
        raise PersistenceConflict("Task is absent")
    return lock_transition_rows(connection, run_id=lineage.run_id,
                                revision_id=lineage.revision_id, task_id=task_id)


def _publication_ref(
    connection: Connection, identity: object, project_id: UUID,
) -> dict[str, Any]:
    """Resolve immutable published metadata without trusting a supplied digest."""
    try:
        artifact = connection.execute(sa.select(m.artifacts).where(
            m.artifacts.c.id == UUID(str(identity)),
            m.artifacts.c.project_id == project_id,
            m.artifacts.c.publication_state == "PUBLISHED")
        ).mappings().one_or_none()
        if artifact is None:
            raise ValueError
    except (ValueError, TypeError):
        raise PersistenceConflict("Approved publication changed or is absent") from None
    return {"id": str(artifact["id"]), "sha256": artifact["sha256"],
            "size_bytes": artifact["size_bytes"]}


def _verify_refs(
    connection: Connection, references: object, project_id: UUID,
) -> list[dict[str, Any]]:
    """Compare each sealed reference with the owning catalog publication."""
    if not isinstance(references, list):
        raise PersistenceConflict("Evidence artifact references are malformed")
    result = []
    for reference in references:
        if not isinstance(reference, dict) or set(reference) != {
            "id", "sha256", "size_bytes",
        }:
            raise PersistenceConflict("Evidence artifact reference is malformed")
        actual = _publication_ref(connection, reference["id"], project_id)
        if reference != actual:
            raise PersistenceConflict("Approved publication changed or is absent")
        result.append(actual)
    return result


class Dispatcher:
    """Persist ownership before transport and fence all application side effects."""

    def __init__(
        self, *, engine: Engine, submission_port: SubmissionPort,
        clock: Clock | None = None, fault_hook: Callable[[str], None] = _noop,
        lease_seconds: float = 30, retry_seconds: float = 2,
    ) -> None:
        """Configure finite delivery leases independently of task retry policy."""
        if (not math.isfinite(lease_seconds) or lease_seconds <= 0
                or not math.isfinite(retry_seconds) or retry_seconds < 0):
            raise ValueError("Dispatch lease and retry durations must be finite")
        self.engine, self.port = engine, submission_port
        self.clock = clock or _Clock()
        self.fault_hook = fault_hook
        self.lease_seconds, self.retry_seconds = lease_seconds, retry_seconds

    def dispatch_once(self, *, event_id: UUID) -> None:
        """Reconcile acceptance using one stable submission key and leased outbox row.

        @relation(F005-SW-002, scope=function, role=Implementation)
        @relation(F005-SW-011, scope=function, role=Implementation)
        @relation(F005-SW-020, scope=function, role=Implementation)
        """
        now = self.clock.now()
        with self.engine.begin() as connection:
            initial = connection.execute(sa.select(m.outbox_events).where(
                m.outbox_events.c.id == event_id)).mappings().one()
            payload = dict(initial["payload"])
            rows = lock_transition_rows(connection, run_id=UUID(payload["run_id"]),
                                        revision_id=UUID(payload["revision_id"]))
            event = connection.execute(sa.select(m.outbox_events).where(
                m.outbox_events.c.id == event_id).with_for_update()).mappings().one()
            if (event["delivery_reference"] is not None
                    or event["state"] in {"delivered", "cancelled"}
                    or (event["lease_until"] is not None and event["lease_until"] > now)
                    or (event["retry_at"] is not None and event["retry_at"] > now)):
                return
            if (rows["run"]["cancel_requested_at"] is not None
                    or rows["run"]["state"] not in {"QUEUED", "RUNNING"}):
                return
            if (payload.get("transition_key") != event["transition_key"]
                    or payload.get("template_version")
                    != rows["run"]["template_version"]
                    or payload.get("segment_kind") not in {"work", "finalize"}):
                raise PersistenceConflict("Transition payload does not match its run")
            lease = now + timedelta(seconds=self.lease_seconds)
            connection.execute(m.outbox_events.update().where(
                m.outbox_events.c.id == event_id).values(
                    state="delivering", lease_until=lease, retry_at=None))
            segment = connection.execute(sa.select(m.segments).where(
                m.segments.c.transition_key == event["transition_key"])
            ).mappings().one_or_none()
            if segment is None:
                connection.execute(m.segments.insert().values(
                    id=uuid5(event_id, "segment"), run_id=rows["run"]["id"],
                    revision_id=rows["revision"]["id"], kind=payload["segment_kind"],
                    transition_key=event["transition_key"],
                    prefect_flow_run_id=None, state="QUEUED"))
        key = str(event["transition_key"])
        self.fault_hook("before_submit")
        try:
            remote = self.port.find(submission_key=key)
            if remote is None:
                remote = self.port.submit(submission_key=key, payload=payload)
        except (
            httpx.HTTPError, TimeoutError, ConnectionError, VersionUnavailable,
        ) as error:
            with self.engine.begin() as connection:
                connection.execute(m.outbox_events.update().where(
                    m.outbox_events.c.id == event_id,
                    m.outbox_events.c.lease_until == lease,
                ).values(state="pending", lease_until=None,
                         retry_at=self.clock.now() + timedelta(
                             seconds=self.retry_seconds)))
            message = ("VERSION_UNAVAILABLE: pinned deployment is unavailable"
                       if isinstance(error, VersionUnavailable) else
                       "DEPENDENCY_UNAVAILABLE: dispatch retry scheduled")
            ObservabilityService(engine=self.engine).append_log(
                run_id=rows["run"]["id"], task_id=None, attempt_id=None,
                stream="dispatcher", message=message,
                timestamp=self.clock.now())
            return
        self.fault_hook("after_submit")
        self.fault_hook("before_ack")
        with self.engine.begin() as connection:
            rows = lock_transition_rows(connection, run_id=UUID(payload["run_id"]),
                                        revision_id=UUID(payload["revision_id"]))
            current = connection.execute(sa.select(m.outbox_events).where(
                m.outbox_events.c.id == event_id).with_for_update()).mappings().one()
            if current["lease_until"] != lease or lease <= self.clock.now():
                raise PersistenceConflict("Delivery ownership expired")
            existing = connection.execute(sa.select(m.segments).where(
                m.segments.c.transition_key == key)).mappings().one_or_none()
            if existing is None:
                connection.execute(m.segments.insert().values(
                    id=uuid5(event_id, "segment"), run_id=rows["run"]["id"],
                    revision_id=rows["revision"]["id"], kind=payload["segment_kind"],
                    transition_key=key, prefect_flow_run_id=remote, state="QUEUED"))
            elif existing["prefect_flow_run_id"] not in {None, remote}:
                raise PersistenceConflict(
                    "Transition already has another remote identity")
            else:
                connection.execute(m.segments.update().where(
                    m.segments.c.id == existing["id"]).values(
                        prefect_flow_run_id=remote))
            connection.execute(m.outbox_events.update().where(
                m.outbox_events.c.id == event_id).values(
                    state="delivered", delivery_reference=str(remote),
                    lease_until=None, retry_at=None))
        self.fault_hook("after_ack")

    def execute_task(self, *, task_id: UUID, runner: Callable[..., Any]) -> UUID | None:
        """Claim bounded task ownership and commit only a still-current result.

        Runners own bounded process execution and publication. This wrapper never
        reclaims uncertain RUNNING attempts: process recovery must first stop them.

        @relation(F005-SW-002, scope=function, role=Implementation)
        """
        now = self.clock.now()
        with self.engine.begin() as connection:
            rows = _task_rows(connection, task_id)
            run, task = rows["run"], rows["task"]
            if run["cancel_requested_at"] is not None:
                raise PersistenceConflict("Run does not permit task execution")
            if task["completed_result_id"] is not None:
                return UUID(str(task["completed_result_id"]))
            if run["state"] != "RUNNING":
                raise PersistenceConflict("Run does not permit task execution")
            policy = RetryPolicy(**task["retry_policy"])
            previous = connection.execute(sa.select(m.attempts).where(
                m.attempts.c.task_id == task_id).order_by(m.attempts.c.number.desc())
                .limit(1).with_for_update()).mappings().one_or_none()
            number, token = 1, 1
            if previous is not None:
                if (previous["state"] in {"RUNNING", "SUCCEEDED", "CANCELLED"}
                        or previous["number"] >= policy.total_attempts
                        or previous["finished_at"] is None
                        or now < previous["finished_at"] + timedelta(
                            seconds=policy.retry_delay_seconds)):
                    raise PersistenceConflict(
                        "Attempt ownership, budget or delay blocks start")
                number, token = previous["number"] + 1, previous["fencing_token"] + 1
            identity = uuid4()
            deadline = now + timedelta(seconds=policy.timeout_seconds)
            connection.execute(m.attempts.insert().values(
                id=identity, task_id=task_id, number=number, state="RUNNING",
                started_at=now, deadline_at=deadline, finished_at=None,
                fencing_token=token, lease_until=deadline, exit_detail=None))
            connection.execute(m.tasks.update().where(m.tasks.c.id == task_id)
                               .values(state="RUNNING"))
        try:
            envelope = runner(run_id=run["id"], revision_id=rows["revision"]["id"],
                              task_id=task_id, attempt_id=identity, fencing_token=token,
                              deadline=deadline)
            if (not isinstance(envelope, Mapping)
                    or envelope.get("contract_version") != "1"
                    or envelope.get("status") not in {
                        "SUCCEEDED", "FAILED", "TIMED_OUT", "CANCELLED"}
                    or not isinstance(envelope.get("structured_data"), dict)
                    or not isinstance(envelope.get("artifact_ids"), list)
                    or not isinstance(envelope.get("diagnostic_refs"), list)):
                raise ValueError("Invalid task result envelope")
        except PersistenceConflict:
            raise
        except Exception:
            self._failed(task_id, identity, token, policy, "FAILED")
            return None
        if envelope["status"] != "SUCCEEDED":
            self._failed(task_id, identity, token, policy, envelope["status"])
            return None
        result_id = uuid4()
        result = {name: envelope[name] for name in (
            "contract_version", "status", "structured_data", "artifact_ids",
            "diagnostic_refs")}
        result.update(id=result_id, task_id=task_id, attempt_id=identity)
        with self.engine.begin() as connection:
            return finalize_task_result(
                connection, task_id=task_id, attempt_id=identity,
                result_id=result_id, result=result, expected_fencing_token=token)

    def _failed(
        self, task_id: UUID, attempt_id: UUID, token: int,
        policy: RetryPolicy, outcome: str,
    ) -> None:
        with self.engine.begin() as connection:
            rows = _task_rows(connection, task_id)
            attempt = connection.execute(sa.select(m.attempts).where(
                m.attempts.c.id == attempt_id).with_for_update()).mappings().one()
            if attempt["fencing_token"] != token or attempt["state"] != "RUNNING":
                raise PersistenceConflict("Attempt owner was fenced")
            if rows["run"]["cancel_requested_at"] is not None:
                outcome = "CANCELLED"
            elif self.clock.now() >= attempt["deadline_at"]:
                outcome = "TIMED_OUT"
            exhausted = attempt["number"] >= policy.total_attempts
            state = ("CANCELLED" if outcome == "CANCELLED" else
                     "FAILED" if exhausted else "RETRY_WAIT")
            connection.execute(m.attempts.update().where(
                m.attempts.c.id == attempt_id).values(
                    state=outcome, finished_at=self.clock.now(), exit_detail={
                        "code": outcome,
                        "message_key": "execution." + outcome.lower(),
                        "retry_not_before": (self.clock.now() + timedelta(
                            seconds=policy.retry_delay_seconds)).isoformat()}))
            connection.execute(m.tasks.update().where(m.tasks.c.id == task_id)
                               .values(state=state))
            if exhausted and outcome != "CANCELLED":
                connection.execute(m.runs.update().where(
                    m.runs.c.id == rows["run"]["id"]).values(
                        state="FAILED", state_version=rows["run"]["state_version"] + 1))

    def execute_segment(
        self, *, transition_key: str, task_runner: Callable[..., Any],
        template: WorkflowTemplate | None = None,
        boundary_handler: BoundaryHandler | None = None,
    ) -> None:
        """Run finite checkpoint work; pending review immediately returns its worker.

        @relation(F005-SW-002, scope=function, role=Implementation)
        """
        with self.engine.begin() as connection:
            segment = connection.execute(sa.select(m.segments).where(
                m.segments.c.transition_key == transition_key)).mappings().one()
            rows = lock_transition_rows(connection, run_id=segment["run_id"],
                                        revision_id=segment["revision_id"])
            run = rows["run"]
            if template is not None:
                template.verify_code()
                if (template.identity.template_id != run["template_id"]
                        or template.identity.version_sha256 != run["template_version"]):
                    raise VersionUnavailable()
            if segment["state"] == "COMPLETED":
                return
            if run["state"] == "WAITING_REVIEW":
                return
            if (run["cancel_requested_at"] is not None
                    or run["state"] not in {"QUEUED", "RUNNING"}):
                raise PersistenceConflict("Segment no longer has execution authority")
            if segment["kind"] == "finalize":
                self._finalize(connection, rows, dict(segment), boundary_handler)
                return
            connection.execute(m.runs.update().where(m.runs.c.id == run["id"])
                               .values(state="RUNNING"))
            task_rows = connection.execute(sa.select(m.tasks).where(
                m.tasks.c.revision_id == segment["revision_id"])).mappings().all()
            if template is None:
                # Direct calls are reserved for trusted finite fixtures. Registered
                # production flows always provide their exact packaged template.
                tasks = [row["id"] for row in sorted(task_rows,
                    key=lambda row: (row["stage_key"], row["task_key"]))]
            else:
                stages = template.manifest["stages"]
                if not isinstance(stages, list):
                    raise PersistenceConflict("Template has no ordered stages")
                by_key = {row["task_key"]: row for row in task_rows}
                tasks = []
                for stage in stages:
                    if not isinstance(stage, dict) or stage["task_key"] not in by_key:
                        raise PersistenceConflict(
                            "Task checkpoint does not match package")
                    tasks.append(by_key[stage["task_key"]]["id"])
                if len(tasks) != len(task_rows):
                    raise PersistenceConflict("Undeclared task checkpoint")
        for task_id in tasks:
            if self.execute_task(task_id=task_id, runner=task_runner) is None:
                return
        with self.engine.begin() as connection:
            rows = lock_transition_rows(connection, run_id=segment["run_id"],
                                        revision_id=segment["revision_id"])
            if rows["run"]["cancel_requested_at"] is not None:
                raise PersistenceConflict("Run was cancelled before checkpoint")
            current_state: str = connection.execute(sa.select(m.segments.c.state).where(
                m.segments.c.id == segment["id"])).scalar_one()
            if current_state == "COMPLETED":
                return
            if boundary_handler is None:
                raise PersistenceConflict("Work requires a registered boundary handler")
            boundary_handler(connection, rows, dict(segment))
            state: str = connection.execute(sa.select(m.runs.c.state).where(
                m.runs.c.id == run["id"])).scalar_one()
            if state != "WAITING_REVIEW":
                raise PersistenceConflict("Work boundary did not persist human review")
            pending = connection.execute(sa.select(m.reviews.c.id).where(
                m.reviews.c.revision_id == segment["revision_id"],
                m.reviews.c.state == "pending")).first()
            if pending is None:
                raise PersistenceConflict("Work boundary has no pending review")
            connection.execute(m.segments.update().where(
                m.segments.c.id == segment["id"]).values(state="COMPLETED"))

    def _finalize(
        self, connection: Connection, rows: dict[str, dict[str, Any]],
        segment: dict[str, Any], handler: BoundaryHandler | None,
    ) -> None:
        if handler is None:
            raise PersistenceConflict(
                "Finalization requires a registered binding validator")
        connection.execute(m.runs.update().where(
            m.runs.c.id == rows["run"]["id"]).values(state="RUNNING"))
        reviews = connection.execute(sa.select(m.reviews).where(
            m.reviews.c.revision_id == rows["revision"]["id"],
            m.reviews.c.state == "decided").with_for_update()).mappings().all()
        approved = []
        for review in reviews:
            decision = connection.execute(sa.select(m.decisions).where(
                m.decisions.c.review_id == review["id"],
                m.decisions.c.outcome == "APPROVE",
                m.decisions.c.binding_sha256 == review["binding_sha256"])
            ).mappings().one_or_none()
            manifest = connection.execute(sa.select(m.evidence_manifests).where(
                m.evidence_manifests.c.id == review["evidence_manifest_id"],
                m.evidence_manifests.c.binding_sha256 == review["binding_sha256"],
                m.evidence_manifests.c.revision_id == rows["revision"]["id"],
                m.evidence_manifests.c.template_version
                == rows["run"]["template_version"])
            ).mappings().one_or_none()
            if decision is not None and manifest is not None:
                approved.append((review, manifest))
        if not approved:
            raise PersistenceConflict("Finalization has no current bound approval")
        if len(approved) != 1:
            raise PersistenceConflict(
                "Finalization requires one current review authority")
        review, manifest = approved[0]
        try:
            binding = InputBinding.from_mapping(manifest["input_binding"])
            current = binding.to_mapping()
            revision = rows["revision"]
            if (binding.sha256 != revision["input_binding_sha256"]
                    or current["revision_id"] != str(revision["id"])
                    or current["scope"] != revision["scope"]
                    or current["parameters"] != revision["parameters"]
                    or current["tool_snapshot"] != revision["tool_snapshot"]
                    or current["input_artifact_refs"] != revision["input_artifact_refs"]
                    or current["correction_instructions"]
                    != revision["correction_instructions"]):
                raise ValueError
            template = current["template"]
            if (not isinstance(template, dict)
                    or template["template_id"] != rows["run"]["template_id"]
                    or template["version_sha256"] != rows["run"]["template_version"]):
                raise ValueError
            definitions = current["gate_definitions"]
            if (not isinstance(definitions, list)
                    or definitions != manifest["gate_definition_versions"]):
                raise ValueError
        except (ValueError, KeyError, TypeError):
            raise PersistenceConflict(
                "Approved input binding is obsolete or malformed") from None
        tasks = connection.execute(sa.select(m.tasks).where(
            m.tasks.c.revision_id == rows["revision"]["id"])).mappings().all()
        if any(t["state"] != "SUCCEEDED" or t["completed_result_id"] is None
               for t in tasks):
            raise PersistenceConflict("Finalization has incomplete required work")
        gates = connection.execute(sa.select(m.gate_evaluations).where(
            m.gate_evaluations.c.revision_id == rows["revision"]["id"])
        ).mappings().all()
        if not gates or any(g["verdict"] not in {"PASS", "HUMAN_REQUIRED"}
                            for g in gates):
            raise PersistenceConflict("Finalization has failed or absent gate evidence")
        expected = {(definition["gate_key"], definition["definition_sha256"])
                    for definition in definitions if isinstance(definition, dict)}
        observed = {(gate["gate_key"], gate["definition_sha256"]) for gate in gates}
        if not expected or expected != observed:
            raise PersistenceConflict(
                "Finalization gate definitions do not match approval")
        self._verify_review_seal(connection, rows, dict(manifest), binding, gates)
        # A registered boundary may impose additional policy. Mandatory evidence
        # integrity above never depends on the callback accepting or checking it.
        handler(connection, rows, segment)
        current_run = connection.execute(sa.select(m.runs).where(
            m.runs.c.id == rows["run"]["id"])).mappings().one()
        if (current_run["cancel_requested_at"] is not None
                or current_run["current_revision_id"] != rows["revision"]["id"]):
            raise PersistenceConflict("Finalization authority changed at its boundary")
        connection.execute(m.runs.update().where(
            m.runs.c.id == rows["run"]["id"]).values(
                state="COMPLETED", state_version=rows["run"]["state_version"] + 1))
        connection.execute(m.segments.update().where(
            m.segments.c.id == segment["id"]).values(state="COMPLETED"))

    def _verify_review_seal(
        self, connection: Connection, rows: dict[str, dict[str, Any]],
        manifest: dict[str, Any], binding: InputBinding,
        gates: Sequence[sa.RowMapping],
    ) -> None:
        """Rebuild the approved seal from exact persisted gate inputs and outputs.

        @relation(F005-SW-011, scope=function, role=Implementation)
        """
        project_id = rows["run"]["project_id"]
        definitions = binding.to_mapping()["gate_definitions"]
        if not isinstance(definitions, list) or len(gates) != len(definitions):
            raise PersistenceConflict(
                "Approved gate evidence is incomplete or ambiguous")
        gate_inputs: list[EvidenceManifest] = []
        evaluations: list[dict[str, Any]] = []
        sealed_refs: dict[str, dict[str, Any]] = {}
        try:
            for definition in definitions:
                if not isinstance(definition, dict):
                    raise ValueError
                evaluation = next(g for g in gates
                                  if g["gate_key"] == definition["gate_key"])
                source = connection.execute(sa.select(m.evidence_manifests).where(
                    m.evidence_manifests.c.id == evaluation["input_manifest_id"],
                    m.evidence_manifests.c.revision_id == rows["revision"]["id"])
                ).mappings().one_or_none()
                if (source is None or source["canonicalization_version"] != "1"
                        or source["template_version"] != rows["run"]["template_version"]
                        or source["input_binding"] != binding.to_mapping()
                        or source["gate_definition_versions"] != [definition]):
                    raise ValueError
                references = _verify_refs(
                    connection, source["artifact_refs"], project_id)
                gate_refs: list[Mapping[str, object]] = list(references)
                gate_input = build_gate_input(binding, gate_refs, definition)
                if source["binding_sha256"] != gate_input.sha256:
                    raise ValueError
                gate_inputs.append(gate_input)
                identities = evaluation["evidence_artifact_ids"]
                if not isinstance(identities, list):
                    raise ValueError
                diagnostic_refs = [_publication_ref(connection, identity, project_id)
                                   for identity in identities]
                evaluations.append({
                    "gate_key": evaluation["gate_key"],
                    "input_binding_sha256": gate_input.sha256,
                    "verdict": evaluation["verdict"], "reason": evaluation["reason"],
                    "evidence_artifact_refs": diagnostic_refs,
                })
                for reference in [*references, *diagnostic_refs]:
                    sealed_refs[reference["id"]] = reference
            sealed = seal_review_manifest(gate_inputs, evaluations)
            actual_refs = _verify_refs(
                connection, manifest["artifact_refs"], project_id)
            expected_refs = [sealed_refs[key] for key in sorted(sealed_refs)]
            if (manifest["canonicalization_version"] != "1"
                    or manifest["binding_sha256"] != sealed.sha256
                    or actual_refs != expected_refs):
                raise ValueError
        except (ValueError, TypeError, KeyError, StopIteration):
            raise PersistenceConflict(
                "Approved review seal is obsolete or malformed") from None

    def dispatch_pending(self, *, limit: int = 50) -> None:
        """Poll a bounded set; row leases serialize competing dispatcher processes."""
        if not 1 <= limit <= 200:
            raise ValueError("Dispatch page limit must be between 1 and 200")
        with self.engine.connect() as connection:
            now = self.clock.now()
            identities: list[UUID] = list(connection.execute(sa.select(
                m.outbox_events.c.id).where(
                m.outbox_events.c.delivery_reference.is_(None),
                m.outbox_events.c.state != "cancelled",
                sa.or_(m.outbox_events.c.retry_at.is_(None),
                       m.outbox_events.c.retry_at <= now),
                sa.or_(m.outbox_events.c.lease_until.is_(None),
                       m.outbox_events.c.lease_until <= now)).order_by(
                    m.outbox_events.c.id).limit(limit)).scalars())
        for identity in identities:
            self.dispatch_once(event_id=identity)
