# Implementation Plan: Local AI workflow orchestrator

**Branch**: `mvp/orchestrator` | **Date**: 2026-11-30 | **Spec**: [brief](spec.md)
**Requirements**: [StrictDoc baseline](requirements.sdoc).
**Approved specification revision**: `a2a3fe1c3911b12465534eecc1e6676330e5e3dc8635288917be32e4c537597e`.
**Authorization**: User selected clarification A and requested planning on 2026-11-30.
**Work item**: `sc-ib1`. **Status**: Design for plan approval.

The Spec Kit helper reports the feature identifier as `BRANCH`; the actual
checkout remains `mvp/orchestrator`. The accepted brief and requirements are
read-only during planning.

## Summary

Build an independent local platform under `orchestrator/`. A user selects a
registered Python workflow version and submits project, scope and parameters.
The first template runs the agent with selected skills, publishes outputs,
executes checks, presents evidence for a human decision and finishes, rejects
or creates a correction revision.

Prefect executes finite background segments. The application database owns
business state, immutable input/evidence bindings and human reviews. Waiting
for review does not hold a worker: the segment persists review state and ends.
A decision atomically records its outcome and an outbox event; a dispatcher
submits the continuation with a stable key. Recovery reconciles incomplete
dispatch and publication without authorizing obsolete work.

The UI and FastMCP use the same application services. PostgreSQL holds searchable
artifact metadata; local S3-compatible storage holds immutable bytes.
See [research](research.md), [ADRs](architecture.sdoc),
[data model](data-model.md) and [application contracts](contracts/application.md).

## Technical Context

**Language/Version**: Python 3.12; strict TypeScript for React/Vite.

**Primary Dependencies**: Prefect OSS 3, FastAPI, FastMCP, Pydantic,
SQLAlchemy 2, Alembic, psycopg and boto3; React, React Router and Vite.
[Research](research.md) records the source-reviewed dependency baseline.
Implementation creates an exact resolver lock and image digests and verifies
their compatibility. Unpinned `latest` images are not acceptance inputs.

**Storage**: PostgreSQL with separate application and Prefect databases/users;
SeaweedFS S3 with persistent master, volume and filer state. Conditional
creation, concurrent writes and restart durability must pass qualification
against the exact selected image, not merely its S3 compatibility claim.

**Testing**: pytest; Ruff; mypy over all new Python modules; frontend tests,
TypeScript, ESLint, Prettier, build and Playwright. Documentation checks use
StrictDoc 0.32.1 in the existing repository `.venv`.

**Target Platform**: One Linux Docker Compose host; Windows contributors may use
Docker Desktop Linux containers. Credentials and installed runtime access are
operator-provided. No Home Assistant dependency or household target.

**Project Type**: Authenticated web application, background worker, dispatcher
and mounted MCP service sharing one domain/application package.

**Performance Goals**: Correct durable transitions and configured attempt limits.
Engineering defaults: active-page polling every two seconds, pagination of 50
records capped at 200, one active managed agent attempt. These are adjustable
implementation settings, not additional stakeholder performance commitments.

**Constraints**: Trusted repository Python templates and installed skills;
one configured operator identity; persistent volumes retained for restart
acceptance. No hostile-code sandbox, retention deletion or visual graph editor.
Runtime secrets are excluded from artifact provenance.

**Scale/Scope**: Multiple logical projects, one initial scoped-agent workflow and
one configurable installed runtime. Dependency outages block progress visibly.

## Constitution Check

Pre-research evaluation: PASS. Post-design validation is required below.
No constitution exception is requested.

| Principle | Design evidence and boundary |
| --- | --- |
| I. Documentation before implementation | Accepted input revision pinned above; new F005 requirements and design precede code. No household safety allocation. |
| II. Typed and documented Python | All new Python modules receive typed public interfaces, purpose docstrings, Ruff and complete subtree mypy coverage. Existing root mypy scope stays intact. |
| III. Verification before deployment | Jurek owns software evidence; Hania owns deployed-system and operator scenarios. No deployment or service restart occurs in this planning stage. |
| IV. Scoped instructions and frontend standards | Separate frontend follows React/TypeScript/Vite, strict checking and equivalent repository frontend scripts; no Home Assistant authentication or hooks. |
| V. Explicit safety contracts | Existing identifiers, household source/configuration, HARA, SYS and SSRD remain unchanged. Artifact/gate failures cannot authorize success. |

The brownfield inventory covers root governance, Spec Kit templates/guards,
StrictDoc tooling, public configuration, existing backend and frontend package
and test settings. Existing application files belong to SafetyComponent; this
design adds a separate product. Installation-owned configuration values are not
inputs to the platform. English documentation and Polish default UI with
English/Polish/German runtime parity follow repository governance.

## Project Structure

### Documentation (this feature)

```text
docs/features/005-agent-workflow-orchestrator/
├── spec.md
├── requirements.sdoc
├── plan.md
├── research.md
├── architecture.sdoc
├── data-model.md
├── quickstart.md
├── verification.json
├── checklists/requirements.md
└── contracts/
    ├── application.md
    └── workflow-adapters.md
```

### Source Code (repository root)

These are implementation destinations, not files claimed to exist at plan time.

```text
orchestrator/
├── compose.yaml
├── .env.example
├── README.md
├── backend/
│   ├── pyproject.toml
│   ├── requirements.lock
│   ├── Dockerfile
│   ├── migrations/
│   ├── src/workflow_platform/
│   │   ├── domain/
│   │   ├── application/
│   │   ├── persistence/
│   │   ├── adapters/
│   │   ├── workflows/
│   │   ├── api/
│   │   ├── mcp/
│   │   └── dispatcher/
│   └── tests/{unit,integration,qualification}/
└── frontend/
    ├── package.json
    ├── package-lock.json
    ├── src/{pages,components,api,locales}/
    └── tests/
```

**Structure Decision**: Self-contained deployable subtree, independently
extractable later; no copying household policy or importing existing backend
runtime modules (F005-ADR-001). Provider adapters own subprocess/schema contracts.
HTTP/MCP handlers and Prefect tasks delegate business transitions to application
services (F005-ADR-004, F005-ADR-005).

Compose runs the application ingress, dispatcher, Prefect execution worker,
Prefect server, PostgreSQL and SeaweedFS master/volume/filer/S3 roles. A backend
multi-stage image builds the frontend and serves its compiled assets through
the same authenticated ASGI ingress; there is no separately exposed Vite server.
The application, dispatcher and worker use the same locked package/image.
Persist PostgreSQL state, SeaweedFS master/volume/filer state and managed worker
workspaces. Migrations run as explicit initialization steps owned separately
by the application and Prefect. Readiness waits for DB migrations, object-store
access, registry load and worker/deployment registration before accepting work.

## Runtime design

1. Submission validates template version and parameters, snapshots non-secret
   input/tool versions and commits run, revision and outbox together.
2. Dispatcher submits a stable segment key to Prefect. Task wrappers claim
   logical tasks with database uniqueness, leases and fencing tokens. Successful
   recorded tasks return their results rather than repeat work (F005-ADR-002).
3. Agent/tool adapters use explicit argument arrays, per-run work directories,
   bounded subprocess groups and captured structured results. A skill is
   versioned runtime input; Markdown prose is not executed as a command.
   Agent-written text cannot issue a deterministic `PASS` (F005-ADR-005).
4. Publication reserves a logical output identity and digest, writes/verifies
   its object, then commits published catalog metadata. Recovery reconciles
   crashes at each boundary; different bytes under the same logical key conflict
   rather than replace accepted content (F005-ADR-003).
5. Gates consume exact versions. Evaluation seals an evidence manifest and
   creates a review. `FAIL` allows correction/rejection and prevents approval.
   The execution segment exits while the run waits (F005-ADR-006).
6. A decision and outbox transition commit under the same run/review lock.
   Approval starts a short finalization segment; corrections create another
   immutable revision and execution segment; rejection ends the run.
7. Cancellation uses the same locking order, invalidates pending review and
   fences obsolete workers. `CANCELLED` is exposed only when managed process
   groups have stopped. Recovery resumes cancellation intent (F005-ADR-002).

[Application contracts](contracts/application.md) define operations and errors;
[template/adapter contracts](contracts/workflow-adapters.md) define execution.
[ADRs](architecture.sdoc) govern deployment isolation (F005-ADR-001) and
presentation/verification ownership (F005-ADR-007).

## Delivery order and verification

Implementation decomposition belongs to Beads after approval. Dependency order:
domain/persistence and migrations; registry and artifact publication; Prefect
dispatch and adapters; gate/review transitions; HTTP/MCP; frontend; Compose;
software qualification; separately authorized system/operator acceptance.

Jurek owns software evidence, including deterministic fault injection at each
outbox/publication boundary. Hania owns system and stakeholder verification on
an authorized isolated Compose target. The primary agent tracks authorization,
candidate fingerprints, evidence and unresolved findings; involve Irena only
when dependency coordination needs a separate owner. No design case is a test result.

### Execution and acceptance batches

Apply the [lean workflow](../../../AGENTS.md#lean-workflow). The existing task
IDs retain their scope, dependencies and evidence. Use the following batches
for dispatch planning and independent acceptance, with one short Beads handoff
and evidence manifest per batch. A batch groups reporting and verification;
its members start only when their own prerequisites are satisfied.

| Batch | Existing tasks | Observable acceptance boundary |
| --- | --- | --- |
| Runtime foundation | T013–T016 | Persisted submission identity and managed-process lifecycle. |
| Execution lifecycle | T017–T022 | Dispatch, observable status, cancellation and ownership fencing. |
| Artifacts | T023–T026 | Immutable publication, discovery and verified download. |
| Gates and review | T027–T030 | Deterministic evidence gates and bound human decisions. |
| Real adapters | T031–T037 | Shared adapter contract and actual runtime, skills, StrictDoc and Beads integrations. |
| Recovery journey | T038–T041 | Restart/reconciliation and representative end-to-end continuation. |
| Product interfaces | T042–T049 | Consistent HTTP, MCP and localized browser journeys. |
| Candidate qualification | T050–T054 | Packaging, complete software checks and usable operator/developer guidance. |
| Authorized acceptance | T055–T061 | Human authorization, real-target cases, restoration and actual human acceptance. |

For each software batch the tester records expected results and baseline before
the corresponding implementation, then independently accepts another author's
product code with per-case verdicts. Existing baseline evidence can be used only
after checking its applicability. An author result is not independent PASS.
No additional test-authorship review is required by default. Keep software,
system, restoration and actual-human verdicts separate even when they share a
manifest. Preserve all 61 verification cases and the live-authorization gates.

New decompositions should use a baseline checkpoint, an implementation outcome
and independent acceptance for a coherent contract, splitting further only for
ownership, dependencies or authorization. Repartitioning registered tasks is a
separate graph revision with old-to-new IDs and retained evidence. Batch labels
alone do not change the registered graph or close tasks. Changes to this plan
and its linked procedures require renewed plan review before product work resumes.

The [verification plan](verification.json) supplies stable cases and complete
requirement coverage; [quickstart](quickstart.md) defines prerequisites, commands,
observations and restoration. Candidate qualification resolves exact dependency
pins, conditional object creation, runtime access and process-group termination
on the selected Linux image. Missing tools fail visibly. The release workflow's
candidate/authorization/system/recovery gates apply to this independent target;
no Home Assistant packaging or household promotion is part of this feature.

## Post-design gate

Before completion: requirements and architecture/verification checks pass,
the approved specification hash remains unchanged, and local links, referenced
paths, Markdown and whitespace are validated. Human plan approval remains
separate. This stage ends after Phase 1 design; no task graph, implementation,
deployment, commit or push is implied.

Post-design constitution evaluation: PASS on 2026-11-30. StrictDoc validates
58 requirements and 7 ADRs; all 61 verification cases have valid references and
the required layer coverage. The approved specification revision is unchanged.
Local links, Markdown tables, referenced UIDs, the active feature pointer and
new-file whitespace pass; the requirements-quality checklist remains 16/16.
Ewa reviewed architecture/contracts consistency; Jurek reviewed software case
coverage and Hania reviewed system/operator procedures and restoration. Their
findings were incorporated. Dependency resolution, service behavior and actual
test execution remain implementation/qualification work. The final plan revision
is recorded outside these hashed artifacts in Beads and the stage report.
