# Python template, gate and adapter contracts

Design for [the plan](../plan.md); governs F005-SYS-001/008/016/017/018/019.
Definitions are trusted, reviewed repository code. UI/MCP accepts selection and
parameters, not executable workflow uploads. Contracts describe interfaces;
they are not implementation bodies or complete tests.

## Registry and versioned execution

| Definition | Required declaration |
| --- | --- |
| WorkflowTemplate | template_id, immutable version_sha256, parameter_schema, ordered stages/dependencies, adapter configurations, retry/timeout policies, gate definitions, review points. |
| Stage | stable stage_key and task_key, adapter kind, declared inputs/output slots, finite total attempts, retry delay and per-attempt timeout. |
| GateDefinition | stable gate_key, definition_sha256, Python callable or pytest selector from a trusted registry, declared artifact inputs and classification rules. |
| ReviewPoint | stable review_key, included gate/evidence selectors and allowed outcome policy; required final review for the representative template. |

The registry is loaded from the packaged application. Template digest covers
workflow code, gate code, dependency lock identity and relevant adapter/skill
versions; release manifests retain the previous package required by active runs.
Registry entries map to immutable deployment/package images retained while runs
reference them. Runtime resolves the exact pinned version or fails with
VERSION_UNAVAILABLE; it never substitutes the newest definition. Workflow/gate
code changes require new submissions; supported scope, parameter, artifact or
tool-profile changes produce an explicit new revision with fresh gates and
human review within the pinned template.

The initial template is `scoped-agent`: prepare declared inputs, run agent with
selected skills, publish declared outputs, run deterministic gates, seal review,
then finalize on approval or run a correction revision. StrictDoc and Beads
stages are selected by validated template parameters with versioned configured
operations; the acceptance fixture exercises both real integrations. No visual
builder, arbitrary uploaded DAG or agent-selected gate bypass is exposed.

## Adapter invocation and result

Invocation fields: invocation_id, contract_version, run_id, revision_id,
task_id, attempt_id, fencing_token, scope, validated parameters, input artifact
references, declared output slots, non-secret tool configuration fingerprint,
deadline and cancellation handle. Artifact retrieval and output publication
occur through scoped services, not arbitrary local paths from a client.

Result fields: contract_version, status (SUCCEEDED/FAILED/TIMED_OUT/CANCELLED),
structured_data, input references, declared output references and diagnostics.
Every output reference includes immutable id/digest/size. Unknown versions,
wrong-project artifacts, malformed output and missing declared outputs fail
validation. Nonzero process exit cannot produce SUCCEEDED. A cancelled or
fenced attempt cannot commit a successful task result.

The adapter executor persists attempts and diagnostic logs, publishes result
artifacts, and only then commits task success. A replay of an already successful
logical task reads the persisted result. A crash after publication but before
task success reconciles its declared slots and result envelope; it does not
blindly regenerate already-published outputs. Uncertain uncommitted execution
may consume another bounded attempt; external exactly-once effects are excluded.

## First integrations

| Adapter | Actual integration and failure contract |
| --- | --- |
| Agent runtime | Operator-configured executable/argument profile in the container; pass structured scope and artifact references through stdin/request file. Capture stdout/stderr/exit and declared output manifest. Acceptance uses an installed real runtime, not an echo-only claim. Missing runtime/credentials produces actionable failure. |
| Skill | Resolve existing SKILL.md and referenced resources inside an allowlisted skill root, snapshot bytes/digests, and supply them as runtime instruction input. Skill content is not interpreted as shell code. Missing/escaping references fail. |
| StrictDoc | Invoke the pinned installed CLI on declared document inputs, preserve validation/export diagnostics and publish generated outputs. Invalid requirements fail the task or check according to its declared stage policy. |
| Beads | Invoke allowlisted CLI operations in a disposable/project-specific Beads workspace with structured JSON output. Capture work IDs and outcome. Never operate on SafetyComponent's live tracking workspace by default. |

Subprocess arguments use arrays, no shell concatenation. Per-invocation working
directories are confined to the platform workspace; no Home Assistant mounts,
Docker socket or host root mount. Only explicit declared input and tool secrets
are exposed. Do not mount the application source/DB credentials writable into
the agent process. This reduces accidental interference within a trusted-code
boundary; it does not claim an adversarial execution sandbox.

Executor creates a process group, terminates it at deadline or cancellation and
escalates to a hard stop after a configured grace period. Recovery reaps managed
orphan processes before replacing an attempt lease. Tool configuration explicitly
documents remote jobs spawned outside that managed process group; the MVP cannot
claim to cancel unrelated external side effects.

## Deterministic gate result

Gate input contains exact scope/input binding, declared published artifact
references and gate definition version. Gate output contains verdict
PASS/FAIL/HUMAN_REQUIRED, nonblank reason and diagnostic/evidence references.
The wrapper records the executable/check version and validates that all references
exist and match their digests before accepting output.

For pytest: successful complete declared checks map to PASS; test failures,
collection errors, no selected tests, exceptions and timeouts map to FAIL.
HUMAN_REQUIRED is an explicit registered rule requiring human judgment, never
an automatic fallback for test execution failure. Repeated identical fixture
inputs/check versions produce identical classifications; timings and log record
IDs are diagnostic fields outside the classification input digest.

Check execution emits diagnostic artifacts before final review evidence is
sealed. The final review manifest refers to gate evaluations and their evidence;
the gate's own input manifest excludes outputs not yet produced, avoiding a
circular hash. A review is an application record with a durable transition;
neither an in-memory Future nor a caller-provided `approved=true` flag is the
source of authority. Required deterministic FAIL cannot be manually overridden.

## Worker and continuation contract

Dispatch payload contains transition_key, run_id, revision_id, segment kind and
template version only; large data stays in artifact storage. Prefect receives a
stable idempotency identity for the segment. Domain wrappers claim tasks under
fencing and compare current revision/cancellation before any side effect.

A segment persists its boundary state before successful exit. Review waiting
holds no worker or thread. Resuming means dispatching the next finite segment
from an accepted, persisted decision event. A lost dispatch response is resolved
through the stable Prefect submission key and application reconciliation, not
through unconditional resubmission with a new identity.
