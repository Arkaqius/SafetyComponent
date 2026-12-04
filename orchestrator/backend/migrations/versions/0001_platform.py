"""Create the initial application-only PostgreSQL schema and immutable guards.

@relation(F005-SW-005, scope=file, role=Implementation)
@relation(F005-SW-006, scope=file, role=Implementation)
@relation(F005-SW-010, scope=file, role=Implementation)
@relation(F005-SW-011, scope=file, role=Implementation)
@relation(F005-SW-013, scope=file, role=Implementation)
@relation(F005-SW-020, scope=file, role=Implementation)
"""

from alembic import op

revision = "0001_platform"
down_revision = None
branch_labels = None
depends_on = None

# Frozen PostgreSQL DDL for this revision, independent of future model changes.
DDL = (
    """
CREATE TABLE projects (
	id UUID NOT NULL,
	name TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_projects PRIMARY KEY (id),
	CONSTRAINT project_name_nonblank CHECK (btrim(name) <> '')
)
""",
    """
CREATE TABLE template_versions (
	template_id TEXT NOT NULL,
	version_sha256 TEXT NOT NULL,
	schema_version BIGINT NOT NULL,
	display_name TEXT NOT NULL,
	parameter_schema JSONB NOT NULL,
	manifest JSONB NOT NULL,
	CONSTRAINT pk_template_versions PRIMARY KEY (template_id, version_sha256),

	CONSTRAINT template_schema_positive CHECK (schema_version > 0),
	CONSTRAINT ck_template_versions_version_sha256 CHECK (version_sha256
~ '^[0-9a-f]{64}$')
)
""",
    """
CREATE TABLE outbox_events (
	id UUID NOT NULL,
	transition_key TEXT NOT NULL,
	kind TEXT NOT NULL,
	payload_version BIGINT NOT NULL,
	payload JSONB NOT NULL,
	state TEXT NOT NULL,
	lease_until TIMESTAMP WITH TIME ZONE,
	retry_at TIMESTAMP WITH TIME ZONE,
	delivery_reference TEXT,
	CONSTRAINT pk_outbox_events PRIMARY KEY (id),
	CONSTRAINT uq_outbox_events_transition_key UNIQUE (transition_key),

	CONSTRAINT outbox_schema_positive CHECK (payload_version > 0)
)
""",
    """
CREATE INDEX ix_outbox_pending ON outbox_events (state, retry_at)
""",
    """
CREATE TABLE idempotency_records (
	principal_id UUID NOT NULL,
	operation TEXT NOT NULL,
	key UUID NOT NULL,
	request_sha256 TEXT NOT NULL,
	result_reference UUID NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_idempotency_records PRIMARY KEY (principal_id, operation,
 key),
	CONSTRAINT ck_idempotency_records_request_sha256 CHECK (request_sha256
~ '^[0-9a-f]{64}$')
)
""",
    """
CREATE TABLE runs (
	id UUID NOT NULL,
	project_id UUID NOT NULL,
	template_id TEXT NOT NULL,
	template_version TEXT NOT NULL,
	state TEXT NOT NULL,
	current_revision_id UUID,
	state_version BIGINT NOT NULL,
	cancel_requested_at TIMESTAMP WITH TIME ZONE,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_runs PRIMARY KEY (id),
	CONSTRAINT uq_runs_id UNIQUE (id, project_id),
	CONSTRAINT fk_runs_template_id_template_versions FOREIGN KEY(template_id,
 template_version) REFERENCES template_versions (template_id, version_sha256),

	CONSTRAINT run_version_positive CHECK (state_version > 0),
	CONSTRAINT run_state CHECK (state IN ('QUEUED','RUNNING','WAITING_REVIEW',
'CANCELLING','CANCELLED','FAILED','REJECTED','COMPLETED')),
	CONSTRAINT fk_runs_project_id_projects FOREIGN KEY(project_id) REFERENCES
projects (id),
	CONSTRAINT ck_runs_template_version CHECK (template_version ~ '^[0-9a-f]{64}$')
)
""",
    """
CREATE TABLE revisions (
	id UUID NOT NULL,
	run_id UUID NOT NULL,
	sequence BIGINT NOT NULL,
	parent_revision_id UUID,
	correction_decision_id UUID,
	correction_instructions TEXT NOT NULL,
	scope TEXT NOT NULL,
	parameters JSONB NOT NULL,
	input_artifact_refs JSONB NOT NULL,
	input_binding_sha256 TEXT NOT NULL,
	tool_snapshot JSONB NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_revisions PRIMARY KEY (id),
	CONSTRAINT uq_revisions_run_id UNIQUE (run_id, sequence),
	CONSTRAINT uq_revisions_id UNIQUE (id, run_id),
	CONSTRAINT fk_revisions_parent_revision_id_revisions FOREIGN KEY(parent_revision_id,
 run_id) REFERENCES revisions (id, run_id),
	CONSTRAINT revision_input_valid CHECK (sequence > 0 AND btrim(scope)
<> ''),
	CONSTRAINT fk_revisions_run_id_runs FOREIGN KEY(run_id) REFERENCES
runs (id),
	CONSTRAINT ck_revisions_input_binding_sha256 CHECK (input_binding_sha256
~ '^[0-9a-f]{64}$')
)
""",
    """
CREATE TABLE segments (
	id UUID NOT NULL,
	run_id UUID NOT NULL,
	revision_id UUID NOT NULL,
	kind TEXT NOT NULL,
	transition_key TEXT NOT NULL,
	prefect_flow_run_id UUID,
	state TEXT NOT NULL,
	CONSTRAINT pk_segments PRIMARY KEY (id),
	CONSTRAINT uq_segments_transition_key UNIQUE (transition_key),
	CONSTRAINT fk_segments_revision_id_revisions FOREIGN KEY(revision_id,
 run_id) REFERENCES revisions (id, run_id),
	CONSTRAINT segment_kind CHECK (kind IN ('work','finalize')),
	CONSTRAINT fk_segments_run_id_runs FOREIGN KEY(run_id) REFERENCES
runs (id)
)
""",
    """
CREATE TABLE tasks (
	id UUID NOT NULL,
	revision_id UUID NOT NULL,
	stage_key TEXT NOT NULL,
	task_key TEXT NOT NULL,
	state TEXT NOT NULL,
	completed_result_id UUID,
	retry_policy JSONB NOT NULL,
	CONSTRAINT pk_tasks PRIMARY KEY (id),
	CONSTRAINT uq_tasks_revision_id UNIQUE (revision_id, task_key),
	CONSTRAINT uq_tasks_id UNIQUE (id, revision_id),
	CONSTRAINT task_state CHECK (state IN ('PENDING','RUNNING','RETRY_WAIT',
'SUCCEEDED','FAILED','CANCELLED')),
	CONSTRAINT fk_tasks_revision_id_revisions FOREIGN KEY(revision_id)
REFERENCES revisions (id)
)
""",
    """
CREATE TABLE evidence_manifests (
	id UUID NOT NULL,
	revision_id UUID NOT NULL,
	binding_sha256 TEXT NOT NULL,
	canonicalization_version TEXT NOT NULL,
	template_version TEXT NOT NULL,
	input_binding JSONB NOT NULL,
	gate_definition_versions JSONB NOT NULL,
	artifact_refs JSONB NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_evidence_manifests PRIMARY KEY (id),
	CONSTRAINT uq_evidence_manifests_binding_sha256 UNIQUE (binding_sha256),

	CONSTRAINT uq_evidence_manifests_id UNIQUE (id, revision_id),
	CONSTRAINT fk_evidence_manifests_revision_id_revisions FOREIGN KEY(revision_id)
REFERENCES revisions (id),
	CONSTRAINT ck_evidence_manifests_binding_sha256 CHECK (binding_sha256
~ '^[0-9a-f]{64}$'),
	CONSTRAINT ck_evidence_manifests_template_version CHECK (template_version
~ '^[0-9a-f]{64}$')
)
""",
    """
CREATE TABLE attempts (
	id UUID NOT NULL,
	task_id UUID NOT NULL,
	number BIGINT NOT NULL,
	state TEXT NOT NULL,
	started_at TIMESTAMP WITH TIME ZONE NOT NULL,
	deadline_at TIMESTAMP WITH TIME ZONE NOT NULL,
	finished_at TIMESTAMP WITH TIME ZONE,
	fencing_token BIGINT NOT NULL,
	lease_until TIMESTAMP WITH TIME ZONE NOT NULL,
	exit_detail JSONB,
	CONSTRAINT pk_attempts PRIMARY KEY (id),
	CONSTRAINT uq_attempts_task_id UNIQUE (task_id, number),
	CONSTRAINT uq_attempts_id UNIQUE (id, task_id),
	CONSTRAINT attempt_counters_positive CHECK (number > 0 AND fencing_token
> 0),
	CONSTRAINT attempt_deadline CHECK (deadline_at > started_at),
	CONSTRAINT attempt_state CHECK (state IN ('RUNNING','SUCCEEDED','FAILED',
'TIMED_OUT','CANCELLED')),
	CONSTRAINT fk_attempts_task_id_tasks FOREIGN KEY(task_id) REFERENCES
tasks (id)
)
""",
    """
CREATE TABLE artifacts (
	id UUID NOT NULL,
	project_id UUID NOT NULL,
	run_id UUID NOT NULL,
	revision_id UUID NOT NULL,
	task_id UUID NOT NULL,
	output_slot TEXT NOT NULL,
	logical_key TEXT NOT NULL,
	sha256 TEXT NOT NULL,
	size_bytes BIGINT NOT NULL,
	media_type TEXT NOT NULL,
	type TEXT NOT NULL,
	tags JSONB NOT NULL,
	producer JSONB NOT NULL,
	object_key TEXT NOT NULL,
	publication_state TEXT NOT NULL,
	CONSTRAINT pk_artifacts PRIMARY KEY (id),
	CONSTRAINT uq_artifacts_logical_key UNIQUE (logical_key),
	CONSTRAINT uq_artifacts_object_key UNIQUE (object_key),
	CONSTRAINT uq_artifacts_project_id UNIQUE (project_id, run_id, revision_id,
 task_id, output_slot),
	CONSTRAINT fk_artifacts_run_id_runs FOREIGN KEY(run_id, project_id)
REFERENCES runs (id, project_id),
	CONSTRAINT fk_artifacts_revision_id_revisions FOREIGN KEY(revision_id,
 run_id) REFERENCES revisions (id, run_id),
	CONSTRAINT fk_artifacts_task_id_tasks FOREIGN KEY(task_id, revision_id)
REFERENCES tasks (id, revision_id),
	CONSTRAINT artifact_size CHECK (size_bytes >= 0),
	CONSTRAINT publication_state CHECK (publication_state IN ('RESERVED',
'CONTENT_VERIFIED','PUBLISHED')),
	CONSTRAINT fk_artifacts_project_id_projects FOREIGN KEY(project_id)
REFERENCES projects (id),
	CONSTRAINT ck_artifacts_sha256 CHECK (sha256 ~ '^[0-9a-f]{64}$')
)
""",
    """
CREATE INDEX ix_artifacts_tags ON artifacts USING gin (tags)
""",
    """
CREATE TABLE gate_evaluations (
	id UUID NOT NULL,
	revision_id UUID NOT NULL,
	gate_key TEXT NOT NULL,
	definition_sha256 TEXT NOT NULL,
	input_manifest_id UUID NOT NULL,
	verdict TEXT NOT NULL,
	reason TEXT NOT NULL,
	evidence_artifact_ids JSONB NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_gate_evaluations PRIMARY KEY (id),
	CONSTRAINT uq_gate_evaluations_revision_id UNIQUE (revision_id, gate_key,
 definition_sha256, input_manifest_id),
	CONSTRAINT fk_gate_evaluations_input_manifest_id_evidence_manifests
FOREIGN KEY(input_manifest_id, revision_id) REFERENCES evidence_manifests
(id, revision_id),
	CONSTRAINT gate_result_valid CHECK (verdict IN ('PASS','FAIL','HUMAN_REQUIRED')
AND btrim(reason) <> ''),
	CONSTRAINT fk_gate_evaluations_revision_id_revisions FOREIGN KEY(revision_id)
REFERENCES revisions (id),
	CONSTRAINT ck_gate_evaluations_definition_sha256 CHECK (definition_sha256
~ '^[0-9a-f]{64}$')
)
""",
    """
CREATE TABLE reviews (
	id UUID NOT NULL,
	revision_id UUID NOT NULL,
	review_key TEXT NOT NULL,
	evidence_manifest_id UUID NOT NULL,
	binding_sha256 TEXT NOT NULL,
	version BIGINT NOT NULL,
	state TEXT NOT NULL,
	created_at TIMESTAMP WITH TIME ZONE NOT NULL,
	CONSTRAINT pk_reviews PRIMARY KEY (id),
	CONSTRAINT uq_reviews_revision_id UNIQUE (revision_id, review_key,
 binding_sha256),
	CONSTRAINT uq_reviews_id UNIQUE (id, binding_sha256),
	CONSTRAINT fk_reviews_evidence_manifest_id_evidence_manifests FOREIGN
KEY(evidence_manifest_id, revision_id) REFERENCES evidence_manifests
(id, revision_id),
	CONSTRAINT review_state CHECK (version > 0 AND state IN ('pending',
'decided','invalidated')),
	CONSTRAINT fk_reviews_revision_id_revisions FOREIGN KEY(revision_id)
REFERENCES revisions (id),
	CONSTRAINT ck_reviews_binding_sha256 CHECK (binding_sha256 ~ '^[0-9a-f]{64}$')
)
""",
    """
CREATE TABLE task_results (
	id UUID NOT NULL,
	task_id UUID NOT NULL,
	attempt_id UUID NOT NULL,
	contract_version TEXT NOT NULL,
	status TEXT NOT NULL,
	structured_data JSONB NOT NULL,
	artifact_ids JSONB NOT NULL,
	diagnostic_refs JSONB NOT NULL,
	CONSTRAINT pk_task_results PRIMARY KEY (id),
	CONSTRAINT uq_task_results_task_id UNIQUE (task_id),
	CONSTRAINT uq_task_results_id UNIQUE (id, task_id),
	CONSTRAINT fk_task_results_attempt_id_attempts FOREIGN KEY(attempt_id,
 task_id) REFERENCES attempts (id, task_id),
	CONSTRAINT result_successful CHECK (status = 'SUCCEEDED'),
	CONSTRAINT fk_task_results_task_id_tasks FOREIGN KEY(task_id) REFERENCES
tasks (id)
)
""",
    """
CREATE TABLE log_entries (
	id UUID NOT NULL,
	run_id UUID NOT NULL,
	task_id UUID,
	attempt_id UUID,
	sequence BIGINT NOT NULL,
	timestamp TIMESTAMP WITH TIME ZONE NOT NULL,
	stream TEXT NOT NULL,
	message TEXT NOT NULL,
	CONSTRAINT pk_log_entries PRIMARY KEY (id),
	CONSTRAINT uq_log_entries_run_id UNIQUE (run_id, sequence),
	CONSTRAINT log_cursor_positive CHECK (sequence > 0),
	CONSTRAINT fk_log_entries_run_id_runs FOREIGN KEY(run_id) REFERENCES
runs (id),
	CONSTRAINT fk_log_entries_task_id_tasks FOREIGN KEY(task_id) REFERENCES
tasks (id),
	CONSTRAINT fk_log_entries_attempt_id_attempts FOREIGN KEY(attempt_id)
REFERENCES attempts (id)
)
""",
    """
CREATE TABLE decisions (
	id UUID NOT NULL,
	review_id UUID NOT NULL,
	outcome TEXT NOT NULL,
	actor_id UUID NOT NULL,
	decided_at TIMESTAMP WITH TIME ZONE NOT NULL,
	reason TEXT NOT NULL,
	binding_sha256 TEXT NOT NULL,
	request_key UUID NOT NULL,
	CONSTRAINT pk_decisions PRIMARY KEY (id),
	CONSTRAINT uq_decisions_review_id UNIQUE (review_id),
	CONSTRAINT fk_decisions_review_id_reviews FOREIGN KEY(review_id, binding_sha256)
REFERENCES reviews (id, binding_sha256),
	CONSTRAINT decision_valid CHECK (outcome IN ('APPROVE','REJECT',
'REQUEST_CORRECTIONS')
AND btrim(reason) <> ''),
	CONSTRAINT ck_decisions_binding_sha256 CHECK (binding_sha256 ~ '^[0-9a-f]{64}$')
)
""",
    """
ALTER TABLE revisions ADD CONSTRAINT fk_revision_correction_decision
FOREIGN KEY(correction_decision_id) REFERENCES decisions (id)
""",
    """
ALTER TABLE runs ADD CONSTRAINT fk_run_current_revision FOREIGN KEY(current_revision_id,
 id) REFERENCES revisions (id, run_id)
""",
    """
ALTER TABLE tasks ADD CONSTRAINT fk_task_completed_result
FOREIGN KEY(completed_result_id,
 id) REFERENCES task_results (id, task_id)
""",
)


def upgrade() -> None:
    """Install durable records, lineage constraints and append-only guards."""
    for statement in DDL:
        op.execute(statement)
    op.execute("""
CREATE FUNCTION reject_snapshot_mutation() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    RAISE EXCEPTION 'Immutable application record' USING ERRCODE = '23514';
END;
$$
""")
    for table in (
        "template_versions", "revisions", "evidence_manifests", "gate_evaluations",
        "decisions", "task_results", "log_entries", "idempotency_records",
    ):
        op.execute(
            f'CREATE TRIGGER immutable_record BEFORE UPDATE OR DELETE ON "{table}" '
            'FOR EACH ROW EXECUTE FUNCTION reject_snapshot_mutation()'
        )
    op.execute("""
CREATE FUNCTION guard_publication() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' OR OLD.publication_state = 'PUBLISHED' THEN
        RAISE EXCEPTION 'Immutable publication' USING ERRCODE = '23514';
    END IF;
    IF (to_jsonb(NEW) - 'publication_state') IS DISTINCT FROM
       (to_jsonb(OLD) - 'publication_state') THEN
        RAISE EXCEPTION 'Publication reservation conflict' USING ERRCODE = '23514';
    END IF;
    IF NEW.publication_state <> OLD.publication_state AND NOT (
        (OLD.publication_state = 'RESERVED' AND
         NEW.publication_state = 'CONTENT_VERIFIED') OR
        (OLD.publication_state = 'CONTENT_VERIFIED' AND
         NEW.publication_state = 'PUBLISHED')
    ) THEN
        RAISE EXCEPTION 'Invalid publication transition' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$
""")
    op.execute('CREATE TRIGGER publication_guard BEFORE UPDATE OR DELETE ON artifacts '
               'FOR EACH ROW EXECUTE FUNCTION guard_publication()')
    op.execute("""
CREATE FUNCTION guard_record_identity() RETURNS trigger LANGUAGE plpgsql AS $$
BEGIN
    IF TG_OP = 'DELETE' OR
       (to_jsonb(NEW) - TG_ARGV::text[]) IS DISTINCT FROM
       (to_jsonb(OLD) - TG_ARGV::text[]) THEN
        RAISE EXCEPTION 'Immutable record identity' USING ERRCODE = '23514';
    END IF;
    IF TG_TABLE_NAME = 'tasks' AND OLD.state = 'SUCCEEDED' AND
       to_jsonb(NEW) IS DISTINCT FROM to_jsonb(OLD) THEN
        RAISE EXCEPTION 'Completed task is immutable' USING ERRCODE = '23514';
    END IF;
    IF TG_TABLE_NAME = 'attempts' THEN
        IF (to_jsonb(NEW)->>'fencing_token')::bigint <
           (to_jsonb(OLD)->>'fencing_token')::bigint OR
           (OLD.state <> 'RUNNING' AND
            to_jsonb(NEW) IS DISTINCT FROM to_jsonb(OLD)) THEN
            RAISE EXCEPTION 'Obsolete attempt mutation' USING ERRCODE = '23514';
        END IF;
    END IF;
    IF TG_TABLE_NAME = 'reviews' AND OLD.state <> 'pending' AND
       NEW.state <> OLD.state THEN
        RAISE EXCEPTION 'Review already resolved' USING ERRCODE = '23514';
    END IF;
    RETURN NEW;
END;
$$
""")
    for table, fields in (
        ("runs", "'state','state_version','current_revision_id','cancel_requested_at'"),
        ("tasks", "'state','completed_result_id'"),
        ("attempts",
         "'state','finished_at','fencing_token','lease_until','exit_detail'"),
        ("reviews", "'state'"),
        ("segments", "'state','prefect_flow_run_id'"),
        ("outbox_events", "'state','lease_until','retry_at','delivery_reference'"),
    ):
        op.execute(
            f'CREATE TRIGGER identity_guard BEFORE UPDATE OR DELETE ON "{table}" '
            f'FOR EACH ROW EXECUTE FUNCTION guard_record_identity({fields})'
        )


def downgrade() -> None:
    """Refuse implicit deletion of retained workflow history."""
    raise RuntimeError("Destructive downgrade requires an explicit recovery procedure")
