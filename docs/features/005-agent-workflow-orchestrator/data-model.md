# Workflow platform data model

Design for [requirements](requirements.sdoc), governed by
[ADRs](architecture.sdoc). PostgreSQL application tables are separate from
Prefect's database and migrations. UI and MCP expose application identities;
Prefect execution IDs are correlated infrastructure references.

## Conventions and ownership

Use UUID identities, timezone-aware UTC timestamps and explicit schema versions.
Store SHA-256 as lowercase 64-character hexadecimal strings. Canonical JSON
bindings use UTF-8, sorted object keys, no insignificant whitespace, no NaN or
Infinity, and schema-defined string/number representations. Arrays retain order
unless their schema explicitly defines a sorted set. The canonicalization
version is itself in each binding; cross-language clients consume the server's
digest rather than recompute an unspecified JSON serialization.

Input/evidence snapshots and published metadata are append-only. State fields
and operational leases can change under compare-and-set transactions. Every
foreign-key reference to an artifact checks project ownership. Project grouping
does not imply separate tenants or security principals.

| Record | Essential fields | Relationships and invariants |
| --- | --- | --- |
| Project | id, name, created_at | Stable grouping; name is nonblank. No deletion in MVP. |
| TemplateVersion | template_id, version_sha256, schema_version, display_name, parameter_schema, manifest | Unique id/version; manifest covers Python code, gates, review points, selected package lock and adapter contracts. Trusted registry only. |
| Run | id, project_id, template_id/version, state, current_revision_id, state_version, cancel_requested_at, created_at | Version selected at submission stays pinned. Lock root for transitions. |
| Revision | id, run_id, sequence, parent_revision_id, correction_decision_id, correction_instructions, scope, parameters, input_artifact_refs, input_binding_sha256, tool_snapshot, created_at | Unique run/sequence; immutable snapshot. New inputs create new revision. Secret references include configuration revision, never secret values. |
| Segment | id, run_id, revision_id, kind, transition_key, prefect_flow_run_id, state | Unique transition_key; kinds work/finalize. Stable submit key for replay/reconciliation. |
| Task | id, revision_id, stage_key, task_key, state, completed_result_id, retry_policy | Unique revision/task_key; prior successful task reused. Attempt total includes the initial attempt. |
| Attempt | id, task_id, number, state, started_at, deadline_at, finished_at, fencing_token, lease_until, exit_detail | Unique task/number; bounded attempts, increasing fencing token; old worker cannot finalize after lease replacement. |
| TaskResult | id, task_id, attempt_id, contract_version, status, structured_data, artifact_ids, diagnostic_refs | Committed successful result immutable; references only verified published outputs. |
| LogEntry | id, run_id, task_id, attempt_id, sequence, timestamp, stream, message | Stable increasing cursor per run; redacted secrets; distinguish log truncation from successful evidence. |
| Artifact | id, project_id, run_id, revision_id, task_id, output_slot, logical_key, sha256, size_bytes, media_type, type, tags, producer, object_key, publication_state | Unique logical_key; bytes/metadata immutable once published. Tags normalized as sorted unique strings. |
| EvidenceManifest | id, revision_id, binding_sha256, canonicalization_version, template_version, input_binding, gate_definition_versions, artifact_refs, created_at | Unique digest; exact artifact id/digest pairs plus ordered gate definitions. Immutable. |
| GateEvaluation | id, revision_id, gate_key, definition_sha256, input_manifest_id, verdict, reason, evidence_artifact_ids, created_at | Unique evaluation logical key; verdict PASS/FAIL/HUMAN_REQUIRED. Sealed result cannot change. |
| Review | id, revision_id, review_key, evidence_manifest_id, binding_sha256, version, state, created_at | Unique revision/review_key/binding; pending/decided/invalidated. State update locks run first. |
| Decision | id, review_id, outcome, actor_id, decided_at, reason, binding_sha256, request_key | One effective decision per review; actor from authenticated context; immutable audit. |
| OutboxEvent | id, transition_key, kind, payload_version, payload, state, lease_until, retry_at, delivery_reference | Unique transition_key; business mutation and enqueue commit atomically. Delivery acknowledged only after correlated acceptance. |
| IdempotencyRecord | principal_id, operation, key, request_sha256, result_reference, created_at | Unique principal/operation/key. Same request returns same resource; changed payload conflicts. |

Decision outcomes: `APPROVE`, `REJECT`, `REQUEST_CORRECTIONS`. Revisions retain
the previous snapshot and decision relation even when current_revision_id moves.
Artifact logical key is the tuple project/run/revision/task/output_slot, encoded
canonically and hashed. Retrying an attempt uses the same slot; correction
revisions use new keys. Content-addressed object keys also include artifact
identity so different projects never share authorization by digest alone.

## Run and task transitions

| Current run state | Event | Next state and side effects |
| --- | --- | --- |
| QUEUED | Work segment begins | RUNNING; claim first eligible task. |
| RUNNING | Gates and evidence sealed | WAITING_REVIEW; create review, end segment, no worker reserved. |
| WAITING_REVIEW | APPROVE current evidence, no required FAIL | QUEUED; finalization outbox; finalized successor commits COMPLETED. |
| WAITING_REVIEW | REQUEST_CORRECTIONS | QUEUED; new linked revision, new work outbox, no successful outcome yet. |
| WAITING_REVIEW | REJECT | REJECTED terminal; no successor dispatch. |
| QUEUED/RUNNING/WAITING_REVIEW | Cancellation committed | CANCELLING; invalidate review, fence dispatch and stop managed execution. |
| CANCELLING | All managed attempts stopped | CANCELLED terminal. |
| QUEUED/RUNNING | Unrecoverable task/dependency error or exhausted retries | FAILED terminal, with reason and diagnostics. |
| Any terminal state | Replayed original mutation | Return recorded decision/resource; do not transition again. |

Finalization segments use RUNNING before committing COMPLETED. Only the current
approved binding can finalize. A required gate FAIL is a reviewable result, so
the run waits with approval disabled; this differs from an execution failure
that prevents an evaluable artifact set. Both are visible to the operator.

Task states: PENDING, RUNNING, RETRY_WAIT, SUCCEEDED, FAILED, CANCELLED.
Timeout is an attempt outcome, not successful completion. At elapsed time
greater than or equal to its configured limit from attempt start, the attempt
stops. Same-process enforcement uses a monotonic timer; restart recovery uses
the persisted UTC deadline and lease to stop or reclaim orphaned execution.
An uncertain attempt is never assumed successful. New attempts remain subject
to the configured total and cancellation intent.

## Transaction and recovery rules

Acquire locks in order Run, Revision, Review, Task, publication record. Reject
state/version/binding mismatch in the same transaction that would commit work.
Cancellation, decision submission and finalization share this boundary.

Run submission commits Revision and initial OutboxEvent atomically. Decision
submission commits Decision, Review transition, new revision if applicable and
one successor OutboxEvent atomically. Dispatcher delivery may repeat: Prefect
submission uses the stable event key and reconciliation finds existing flow
reference after a lost response. Domain task claims independently prevent a
duplicate orchestration delivery from executing a completed logical task.

The dispatcher uses leased pending records and bounded backoff, with visible
delivery diagnostics. Retry is safe because the transition key is stable;
database/Prefect network delivery is not presented as a distributed transaction.
Restart never resubmits work merely because a UI client reconnects.

Cancellation cannot erase a decision already committed. If cancellation wins
the run lock, later decision returns conflict; if approval wins first,
cancellation fences its queued continuation before starting work. Final terminal
completion wins over a later cancellation request and returns terminal state.

## Publication state machine

`RESERVED → CONTENT_VERIFIED → PUBLISHED`; publication errors remain retryable
or become an explicit failed task outcome. Search/download expose only PUBLISHED.

1. Reserve identity, logical key, expected digest, size and metadata in PG.
   A competing reservation with different bytes/metadata is a conflict.
2. Write the immutable object with conditional create. If it already exists,
   verify actual bytes/digest/size against the reservation. S3 ETag alone is
   not a SHA-256 guarantee. No runtime overwrite or deletion permission.
3. Verify content and commit catalog publication. A crash before this commit
   leaves an invisible reservation that the reconciler can verify and publish.
4. A lost response after commit returns the same published identity on retry.
   Partial or orphaned staging bytes never count as positive publication.

Publication does not imply gate success. A fence/cancellation check precedes
adoption of an output as the task result. A cancelled attempt's already-published
artifact stays in history but cannot authorize continuation. Agent work may be
retried after uncertain process failure; exactly-once external side effects are
outside the trusted-local MVP. Logical published output identity is deduplicated.

## Evidence and invalidation

Gate inputs comprise the input binding and upstream published artifacts. Gate
output diagnostics are published before sealing the final review manifest,
which contains evaluations and their evidence references. This avoids a digest
cycle between a gate's input and its own output. A gate output never rewrites
its input manifest.

Supported scope, parameter, artifact, skill and tool-profile configuration changes
create a distinct input revision and fresh evaluation/review within the pinned
template. Template/gate code/version mutation is refused; changed registered
versions require a new run with a distinct binding. No gate or decision crosses
either boundary. Historical reviews remain auditable. Deploying a newer template
does not silently migrate a pending run; the retained package
must be available to continue its pinned version or continuation fails visibly.
TemplateVersion maps to its immutable Prefect deployment/package image; do not
update that deployment's code while active runs reference it. Correction input
changes within its parameter schema create a new revision. Code/version changes
are refused in place and require a new run; attempting them cannot reuse the
old approval. Correction reason text is included as new instruction input even
when other fields inherit unchanged. Only supported declared tool profiles can
change; no client-supplied executable string enters the revision.

No retention cleanup, artifact deletion API, password record, token value or
household entity identifier is part of this model. Authentication configuration
maps the single operator credential to a stable actor id, separate from secrets.
