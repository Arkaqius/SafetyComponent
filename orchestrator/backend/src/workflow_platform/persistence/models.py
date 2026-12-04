"""Map durable application records with explicit integrity constraints.

@relation(F005-SW-002, scope=file, role=Implementation)
@relation(F005-SW-005, scope=file, role=Implementation)
@relation(F005-SW-006, scope=file, role=Implementation)
@relation(F005-SW-010, scope=file, role=Implementation)
@relation(F005-SW-011, scope=file, role=Implementation)
@relation(F005-SW-013, scope=file, role=Implementation)
"""

from typing import Any

import sqlalchemy as sa
from sqlalchemy.dialects.postgresql import JSONB

metadata = sa.MetaData(naming_convention={
    "pk": "pk_%(table_name)s", "uq": "uq_%(table_name)s_%(column_0_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "ix": "ix_%(table_name)s_%(column_0_name)s",
})


def _id(name: str = "id", target: str | None = None,
        *, nullable: bool = False, primary: bool = False) -> sa.Column[Any]:
    args = [] if target is None else [sa.ForeignKey(target)]
    return sa.Column(name, sa.Uuid, *args, nullable=nullable,
                     primary_key=primary or name == "id")


def _text(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.Text, nullable=nullable)


def _json(name: str) -> sa.Column[Any]:
    return sa.Column(name, JSONB, nullable=False)


def _time(name: str, *, nullable: bool = False) -> sa.Column[Any]:
    return sa.Column(name, sa.DateTime(timezone=True), nullable=nullable)


def _int(name: str) -> sa.Column[Any]:
    return sa.Column(name, sa.BigInteger, nullable=False)


def _check(expression: str, name: str) -> sa.CheckConstraint:
    return sa.CheckConstraint(expression, name=name)


projects = sa.Table("projects", metadata, _id(), _text("name"), _time("created_at"),
                    _check("btrim(name) <> ''", "project_name_nonblank"))
template_versions = sa.Table(
    "template_versions", metadata, _text("template_id"), _text("version_sha256"),
    _int("schema_version"), _text("display_name"), _json("parameter_schema"),
    _json("manifest"), sa.PrimaryKeyConstraint("template_id", "version_sha256"),
    _check("schema_version > 0", "template_schema_positive"),
)
runs = sa.Table(
    "runs", metadata, _id(), _id("project_id", "projects.id"),
    _text("template_id"), _text("template_version"), _text("state"),
    _id("current_revision_id", nullable=True), _int("state_version"),
    _time("cancel_requested_at", nullable=True), _time("created_at"),
    sa.UniqueConstraint("id", "project_id"),
    sa.ForeignKeyConstraint(["template_id", "template_version"],
                            ["template_versions.template_id",
                             "template_versions.version_sha256"]),
    _check("state_version > 0", "run_version_positive"),
    _check("state IN ('QUEUED','RUNNING','WAITING_REVIEW','CANCELLING',"
           "'CANCELLED','FAILED','REJECTED','COMPLETED')", "run_state"),
)
revisions = sa.Table(
    "revisions", metadata, _id(), _id("run_id", "runs.id"), _int("sequence"),
    _id("parent_revision_id", nullable=True),
    _id("correction_decision_id", nullable=True), _text("correction_instructions"),
    _text("scope"), _json("parameters"), _json("input_artifact_refs"),
    _text("input_binding_sha256"), _json("tool_snapshot"), _time("created_at"),
    sa.UniqueConstraint("run_id", "sequence"), sa.UniqueConstraint("id", "run_id"),
    sa.ForeignKeyConstraint(["parent_revision_id", "run_id"],
                            ["revisions.id", "revisions.run_id"]),
    sa.ForeignKeyConstraint(["correction_decision_id"], ["decisions.id"],
                            use_alter=True, name="fk_revision_correction_decision"),
    _check("sequence > 0 AND btrim(scope) <> ''", "revision_input_valid"),
)
runs.append_constraint(sa.ForeignKeyConstraint(
    ["current_revision_id", "id"], ["revisions.id", "revisions.run_id"],
    use_alter=True, name="fk_run_current_revision",
))
segments = sa.Table(
    "segments", metadata, _id(), _id("run_id", "runs.id"), _id("revision_id"),
    _text("kind"), _text("transition_key"),
    _id("prefect_flow_run_id", nullable=True), _text("state"),
    sa.UniqueConstraint("transition_key"),
    sa.ForeignKeyConstraint(["revision_id", "run_id"],
                            ["revisions.id", "revisions.run_id"]),
    _check("kind IN ('work','finalize')", "segment_kind"),
)
tasks = sa.Table(
    "tasks", metadata, _id(), _id("revision_id", "revisions.id"),
    _text("stage_key"), _text("task_key"), _text("state"),
    _id("completed_result_id", nullable=True), _json("retry_policy"),
    sa.UniqueConstraint("revision_id", "task_key"),
    sa.UniqueConstraint("id", "revision_id"),
    _check("state IN ('PENDING','RUNNING','RETRY_WAIT','SUCCEEDED','FAILED',"
           "'CANCELLED')", "task_state"),
)
attempts = sa.Table(
    "attempts", metadata, _id(), _id("task_id", "tasks.id"), _int("number"),
    _text("state"), _time("started_at"), _time("deadline_at"),
    _time("finished_at", nullable=True), _int("fencing_token"), _time("lease_until"),
    _json("exit_detail"), sa.UniqueConstraint("task_id", "number"),
    sa.UniqueConstraint("id", "task_id"),
    _check("number > 0 AND fencing_token > 0", "attempt_counters_positive"),
    _check("deadline_at > started_at", "attempt_deadline"),
    _check("state IN ('RUNNING','SUCCEEDED','FAILED','TIMED_OUT','CANCELLED')",
           "attempt_state"),
)
# A missing diagnostic is represented as SQL NULL, not a required JSON object.
attempts.c.exit_detail.nullable = True
task_results = sa.Table(
    "task_results", metadata, _id(), _id("task_id", "tasks.id"), _id("attempt_id"),
    _text("contract_version"), _text("status"), _json("structured_data"),
    _json("artifact_ids"), _json("diagnostic_refs"),
    sa.UniqueConstraint("task_id"), sa.UniqueConstraint("id", "task_id"),
    sa.ForeignKeyConstraint(["attempt_id", "task_id"],
                            ["attempts.id", "attempts.task_id"]),
    _check("status = 'SUCCEEDED'", "result_successful"),
)
tasks.append_constraint(sa.ForeignKeyConstraint(
    ["completed_result_id", "id"], ["task_results.id", "task_results.task_id"],
    use_alter=True, name="fk_task_completed_result",
))
log_entries = sa.Table(
    "log_entries", metadata, _id(), _id("run_id", "runs.id"),
    _id("task_id", "tasks.id", nullable=True),
    _id("attempt_id", "attempts.id", nullable=True), _int("sequence"),
    _time("timestamp"), _text("stream"), _text("message"),
    sa.UniqueConstraint("run_id", "sequence"),
    _check("sequence > 0", "log_cursor_positive"),
)
artifacts = sa.Table(
    "artifacts", metadata, _id(), _id("project_id", "projects.id"),
    _id("run_id"), _id("revision_id"), _id("task_id"), _text("output_slot"),
    _text("logical_key"), _text("sha256"), _int("size_bytes"),
    _text("media_type"), _text("type"), _json("tags"), _json("producer"),
    _text("object_key"), _text("publication_state"),
    sa.UniqueConstraint("logical_key"), sa.UniqueConstraint("object_key"),
    sa.UniqueConstraint("project_id", "run_id", "revision_id", "task_id",
                        "output_slot"),
    sa.ForeignKeyConstraint(["run_id", "project_id"], ["runs.id", "runs.project_id"]),
    sa.ForeignKeyConstraint(["revision_id", "run_id"],
                            ["revisions.id", "revisions.run_id"]),
    sa.ForeignKeyConstraint(["task_id", "revision_id"],
                            ["tasks.id", "tasks.revision_id"]),
    _check("size_bytes >= 0", "artifact_size"),
    _check("publication_state IN ('RESERVED','CONTENT_VERIFIED','PUBLISHED')",
           "publication_state"),
)
evidence_manifests = sa.Table(
    "evidence_manifests", metadata, _id(), _id("revision_id", "revisions.id"),
    _text("binding_sha256"), _text("canonicalization_version"),
    _text("template_version"), _json("input_binding"),
    _json("gate_definition_versions"), _json("artifact_refs"), _time("created_at"),
    sa.UniqueConstraint("binding_sha256"), sa.UniqueConstraint("id", "revision_id"),
)
gate_evaluations = sa.Table(
    "gate_evaluations", metadata, _id(), _id("revision_id", "revisions.id"),
    _text("gate_key"), _text("definition_sha256"), _id("input_manifest_id"),
    _text("verdict"), _text("reason"), _json("evidence_artifact_ids"),
    _time("created_at"),
    sa.UniqueConstraint("revision_id", "gate_key", "definition_sha256",
                        "input_manifest_id"),
    sa.ForeignKeyConstraint(["input_manifest_id", "revision_id"],
                            ["evidence_manifests.id",
                             "evidence_manifests.revision_id"]),
    _check("verdict IN ('PASS','FAIL','HUMAN_REQUIRED') AND btrim(reason) <> ''",
           "gate_result_valid"),
)
reviews = sa.Table(
    "reviews", metadata, _id(), _id("revision_id", "revisions.id"),
    _text("review_key"), _id("evidence_manifest_id"), _text("binding_sha256"),
    _int("version"), _text("state"), _time("created_at"),
    sa.UniqueConstraint("revision_id", "review_key", "binding_sha256"),
    sa.UniqueConstraint("id", "binding_sha256"),
    sa.ForeignKeyConstraint(["evidence_manifest_id", "revision_id"],
                            ["evidence_manifests.id",
                             "evidence_manifests.revision_id"]),
    _check("version > 0 AND state IN ('pending','decided','invalidated')",
           "review_state"),
)
decisions = sa.Table(
    "decisions", metadata, _id(), _id("review_id"), _text("outcome"),
    _id("actor_id"), _time("decided_at"), _text("reason"),
    _text("binding_sha256"), _id("request_key"), sa.UniqueConstraint("review_id"),
    sa.ForeignKeyConstraint(["review_id", "binding_sha256"],
                            ["reviews.id", "reviews.binding_sha256"]),
    _check("outcome IN ('APPROVE','REJECT','REQUEST_CORRECTIONS') "
           "AND btrim(reason) <> ''", "decision_valid"),
)
outbox_events = sa.Table(
    "outbox_events", metadata, _id(), _text("transition_key"), _text("kind"),
    _int("payload_version"), _json("payload"), _text("state"),
    _time("lease_until", nullable=True), _time("retry_at", nullable=True),
    _text("delivery_reference", nullable=True), sa.UniqueConstraint("transition_key"),
    _check("payload_version > 0", "outbox_schema_positive"),
)
idempotency_records = sa.Table(
    "idempotency_records", metadata, _id("principal_id", primary=True),
    sa.Column("operation", sa.Text, primary_key=True), _id("key", primary=True),
    _text("request_sha256"), _id("result_reference"), _time("created_at"),
)

# Keep canonical hashes and nonblank operational keys valid beyond repository APIs.
for _table in metadata.tables.values():
    for _column in _table.columns:
        if "sha256" in _column.name or _column.name == "template_version":
            _table.append_constraint(_check(
                f"{_column.name} ~ '^[0-9a-f]{{64}}$'",
                f"ck_{_table.name}_{_column.name}",
            ))
sa.Index("ix_artifacts_tags", artifacts.c.tags, postgresql_using="gin")
sa.Index("ix_outbox_pending", outbox_events.c.state, outbox_events.c.retry_at)
