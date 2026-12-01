# Workflow orchestrator validation guide

This is the planning-stage validation procedure for `sc-ib1`, not evidence of
implemented behavior or an authorization to install or operate a target.
Read the approved [brief](spec.md), [requirements](requirements.sdoc) and
[verification matrix](verification.json). The baseline is the approved specification
artifact hash `a2a3fe1c3911b12465534eecc1e6676330e5e3dc8635288917be32e4c537597e`;
execution must also identify the approved plan revision.
Use the [application contract](contracts/application.md),
[adapter contract](contracts/workflow-adapters.md) and [data model](data-model.md)
for exact request fields, revision rules and persistence identities.

The commands below run from the repository root in PowerShell unless stated
otherwise. Commands labelled **planned** depend on implementation artifacts that
do not exist at plan approval; their absence blocks execution rather than proving
a pass. Do not execute target procedures during planning. Implementation and test
bodies belong to subsequent approved Beads work.

## Ownership and acceptance gates

Jurek owns static analysis, lint, unit, software integration and candidate
qualification in local fixtures or software test environments. Hania exclusively
owns SYS procedures on an authorized real isolated deployment and facilitates
stakeholder validation with the actual human operator. An automated fixture or
Hania's simulated operator exercise alone does not establish stakeholder acceptance.

The matrix uses `stakeholder`, `system`, `static`, `unit` and `integration` as
specified by the [verification contract](../../../CONTRIBUTING.md#planning-verification).
Software qualification is an evidence gate, not another matrix method. Six STK,
26 SYS and 26 SW UIDs are covered; additional static and unit cases supplement
the individual integration cases. Case IDs are stable and match the matrix.

Apply the candidate, authorization, system and recovery gate order in the
[release workflow](../../RELEASE_WORKFLOW.md). Its Home Assistant installation
and household-promotion steps are inapplicable to this separate product. No
Home Assistant credentials, services or actuators enter this exercise. Passing
software checks neither authorizes deployment nor substitutes for SYS evidence.

## Checks available during planning

Use the development environment with the pinned StrictDoc dependency installed.
These commands validate document structure and planned coverage only:

```powershell
python tools/strictdoc_workflow.py requirements docs/features/005-agent-workflow-orchestrator
python tools/strictdoc_workflow.py architecture docs/features/005-agent-workflow-orchestrator --verification-plan
git diff --check
```

A nonzero exit blocks the corresponding planning check. Recheck the approved
specification hash with the workflow's artifact-binding procedure; do not infer
approval from a single file checksum or an unchanged branch name.

## Target authorization, prerequisites and restoration

Before any real-target action, Hania and Irena record the authorized candidate
commit, immutable application and dependency image digests, target alias,
redacted configuration fingerprint, allowed actions, operator identity and time
window. Authorization must explicitly cover container recreation, service
interruption, configured runtime execution, failure injection, publication tests
and the disposable StrictDoc/Beads workspace. Use nonproduction fixtures and
dedicated volumes, database users and buckets. Tests must not address an existing
household stack or real project work tracker.

The planned installation needs Docker Compose, persistent PostgreSQL databases
separated for Prefect and application data, Prefect OSS, local SeaweedFS S3,
the application, worker, FastMCP endpoint and operator UI. Resolve tested image
digests before qualification; a release label alone is insufficient. Supply one
operator-owned environment file outside version control for endpoints, storage,
runtime command and Basic authentication credentials. Do not print resolved
Compose secrets into evidence. A configured installed runtime command must exist
in the worker execution environment; credentials for any external runtime must
be operator-supplied. Existing skill content and tool configurations need exact
versions or content digests. Install StrictDoc and Beads in disposable workspaces.

Capture the pretest candidate/configuration, volume identities, known artifact
checksums, pending-review snapshot and a usable restoration point. Rehearse the
documented restoration procedure on disposable data before destructive fault
injection. Service-restart scenarios retain volumes; host/volume loss, disaster
recovery and automatic retention cleanup are outside the approved scope.

Before each perturbation or restart, including the second restart and the fresh
correction review, capture that same baseline again and agree the stop and
restoration steps. Stop on missing volumes, candidate/digest/configuration
mismatch, unhealthy recovery, artifact/review drift, orphan managed processes or
an unauthorized continuation. Restore and verify the recorded baseline before
continuing; record inability to restore as failed or blocked acceptance.

After each scenario restore injected clocks, dependency availability, credentials,
gate versions and runtime command configuration. Hania verifies all services
ready, original candidate/configuration restored if rollback was needed, retained
run/review identities and artifact checksums correct, no orphan managed process
and no pending unauthorized continuation. Record restoration as passed, failed or
blocked; failure blocks dependent acceptance. Never use `down -v`, delete buckets
or erase database volumes as a restart procedure. Stop on unintended access to
out-of-scope services and report the boundary violation.

## Planned installation and software commands

The following paths, dependencies, scripts and pytest selectors are **planned**
interfaces for implementation. The implementation must provide them before these
commands become runnable. This guide does not claim that they already exist.
Use Python 3.12 and the orchestrator frontend's declared Node version.

```powershell
python -m pip install -e './orchestrator/backend[dev]'
python -m ruff check orchestrator/backend
python -m mypy --config-file orchestrator/backend/pyproject.toml
python -m pytest orchestrator/backend/tests/unit
python -m pytest orchestrator/backend/tests/integration
python -m pytest orchestrator/backend/tests/qualification
```

The planned mypy configuration covers all `src/workflow_platform` modules.
Integration/qualification fixtures provision isolated software services and
subprocesses; they must not install onto or test a real deployed target. Capture
dependency versions, pytest results and nonzero exits. Missing executables,
skipped required cases or unavailable services are blocked coverage.

Planned frontend commands from `orchestrator/frontend` are `npm ci`, `npm test`,
`npm run typecheck`, `npm run lint -- --max-warnings=0`, `npm run format:check`
and `npm run build`. Provide browser regressions for the changed UI journeys.
Do not report existing SafetyComponent frontend results as orchestrator evidence.

For a selected SW integration case, replace hyphens with underscores in its ID;
planned pytest test names include that selector, for example:

```powershell
python -m pytest orchestrator/backend/tests/integration -k F005_SW_011
python -m pytest orchestrator/backend/tests/unit -k F005_UNIT_BOUNDARIES
python -m pytest orchestrator/backend/tests/qualification -k F005_SW_024
```

Use the same case ID in test docstrings/StrictDoc Test links and run records.
Each planned selector must collect the intended tests; zero collected or all
selected cases skipped is blocked coverage even if a wrapper reports success.
Unit tests do not replace the required integration observations. Static cases
use the commands above plus inspection of Compose/environment/dependency and
locale declarations; the actual file references accompany their evidence.

The following **planned, authorized-target-only** commands assume the operator
sets `$F005EnvironmentFile` to the private installation configuration path and
`$F005ComposeProject` to the dedicated test-stack name. Hania checks both before
execution. These commands create or recreate the whole isolated stack; persistent
volumes are retained. The second command is the restart operation used below.

```powershell
docker compose --project-name $F005ComposeProject --env-file $F005EnvironmentFile -f orchestrator/compose.yaml up -d --wait
docker compose --project-name $F005ComposeProject --env-file $F005EnvironmentFile -f orchestrator/compose.yaml up -d --force-recreate --wait
```

## Shared fixtures and control procedure

Seed projects A/B and intersecting artifacts varying project, run, task, type and
tags. Include empty, binary and text content, missing IDs and incomplete uploads.
Record original SHA-256 independently of the catalog. Keep input/template/tool/
skill/gate versions and each expected manifest digest in the case record.

Through UI or the matching authenticated MCP operations, select a registered
template, create a project/run with scope and parameters, poll stage/task/attempt
state and logs, locate artifacts and open the pending review. Use the interface
contract for request fields; human decisions carry current expected version,
binding SHA-256, outcome and nonblank reason. Replays use the same idempotency
key and body; changed bodies under a key are conflicts. Actor comes from trusted
authenticated context. Never fabricate a human approval as agent output.

Run the matching controls through both channels: registered workflows,
project/run creation and listing, detail/log retrieval, cancellation, all five
artifact filters and download, review inspection and each supported decision.
Compare persisted identity/state, not just displayed text. Missing/invalid
credentials must be denied on UI, API, MCP, search and content retrieval without
data leakage or mutation, including attempts to bypass the gateway. A caller's
actor field cannot impersonate another human. Store no credential values in logs.
For browser mutations also test absent/invalid session CSRF token and rejected
Origin. Inspect network exposure for anonymous alternate Prefect/S3/admin paths;
all must remain private. Tool calls use explicit credentials and cannot assert
human identity through an adapter result.
Run an isolated runtime task without operator decision credentials and attempt
decision-service access using only its runtime credentials. Expect denial with
no leaked review data or state change; inspect process configuration to confirm
operator credentials were not passed into the task.

## Mandatory restart and decision procedures

Run these as SW integration/qualification fixtures for `F005-SW-002`,
`F005-SW-011`, `F005-SW-013`, `F005-SW-024`, `F005-SW-025`; Hania independently
runs the real-target equivalents for `F005-SYS-002`, `F005-SYS-011`,
`F005-SYS-013`, `F005-SYS-024`, `F005-SYS-025`. The human stakeholder exercises
the corresponding STK journeys. Neither layer inherits another layer's verdict.

1. **Approve path:** start the representative workflow with real configured
   runtime/skill/StrictDoc/Beads tasks, publication and deterministic PASS. Confirm
   `WAITING_REVIEW`, never `COMPLETED`, before a human decision. Record run,
   completed task/attempt IDs, artifact IDs/checksums, gate, manifest and review.
   Disconnect the client. Recreate every service with volumes retained, reconnect
   and compare the snapshot. Repeat that full restart a second time while review
   is still pending. No completed task reruns or logical artifact republishes.
   The human then approves current evidence; submit the identical decision twice
   more. Expect one effective decision and one `QUEUED`/outbox continuation to
   the finite finalizer. The finalizer rechecks current binding/cancellation and
   commits one terminal outcome without rerunning earlier work. Interrupt and
   recover between approval and finalization to verify that distinction.
2. **Corrections path:** use a separate run. At its pending review repeat the
   same two complete service restarts and snapshot comparisons. The human requests
   corrections with a reason; replay that decision twice. Expect one linked new
   revision in the same run and one continuation. Old inputs/artifacts/gates/
   decisions remain unchanged and downloadable. Fresh gates and a fresh review
   are mandatory. Approval using the old review/binding is refused. At the fresh
   review again restart twice before a current human approval and replay twice;
   exactly one successful terminal outcome follows that current approval.
3. **Decision-commit interruption:** repeat both paths with controlled termination
   immediately before decision commit, after commit before response and after
   outbox dispatch before acknowledgement. Recover and replay the same key/body;
   uncommitted actions have no effect, committed ones return their recorded
   outcome, and the reconciled outbox never causes a second effective transition.
   Race approve/reject/corrections and cancellation against the same pending
   review. Only one applicable effective transition may win; cancellation cannot
   be reversed by a late approval. Retry must not mean exactly-once agent work.
4. **Gate and binding counterexamples:** run every PASS/FAIL/HUMAN_REQUIRED ×
   approve/reject/corrections/undecided combination, including multiple gates
   with one FAIL. PASS alone and undecided HUMAN_REQUIRED cannot complete the
   representative workflow; FAIL cannot be overridden. With FAIL the human may
   reject or request corrections, not approve it. Missing/malformed/timed-out/
   errored evidence is blocking. Independently change scope, parameters, template/
   workflow version, tool configuration, skill/runtime/check version, gate
   definition, artifact identity and digest at the revision/transition boundary.
   Supported same-template correction inputs create a new immutable revision and
   require fresh evaluation and human review; exercise positive rebinding as well
   as stale-approval refusal. Forbidden template code/version mutation is refused
   before accepting changed bound state, never silently migrated. An unavailable
   pinned package blocks until exact-version restoration or a separately created
   run. In every category prior approval cannot authorize changed evidence. Use
   correction input fields from the application contract, not invented UI controls.
   Include correction requests with and without supported replacements. Invalid
   correction inputs must be rejected before consuming the pending review; other
   outcomes must reject correction-only fields. A reason-only correction still
   supplies recorded instructions and produces the fresh correction cycle.
   For changed workflow/gate definitions, create distinct trusted versioned
   fixtures/new runs with genuinely different bindings and fresh evaluations/
   reviews, then attempt the earlier gate/approval at their transition boundary.
   Expect refusal there too. Keep this positive changed-binding observation
   separate from rejection of an unchanged same-run mutation request; that
   rejection alone does not demonstrate a new revision or complete SYS-012.

## Case procedures and observable checkpoints

Each row applies separately to the named SW case (Jurek's local software
integration selector) and SYS case (Hania's authorized real-target procedure).
Their complete expected results are in `verification.json`. Use the shared
fixtures and steps above, then make every observation in the row; a visual
success message without persisted/evidence checks is insufficient.

| Case IDs | Procedure, inputs and required observations |
| --- | --- |
| F005-SW-001 / F005-SYS-001 | Submit missing project/scope, unknown template and invalid parameters, then two valid runs. Inspect committed input revisions before first dispatch; register a newer template and prove old runs retain their version. Make a pinned version unavailable: fail explicitly rather than substitute latest. Observe template-created gates/reviews. |
| F005-SW-002 / F005-SYS-002 | Close client during execution; restart after a completed task and at review. Compare all recorded identities, stages, attempts and logs; no completed task redispatch or automatic approval. Use restart procedure 1. |
| F005-SW-003 / F005-SYS-003 | Use finite attempts, a failing executable and controlled clock at limit−epsilon, limit and limit+epsilon. Inspect start/deadline/end/outcome; no early timeout or retry, termination at deadline, no excess attempt or successor on exhausted failure; recover within allowed attempts. |
| F005-SW-004 / F005-SYS-004 | Cancel during managed execution and pending review, interrupt cancellation and restart. Inspect cancellation intent, stopped process and absence of dispatch; terminal CANCELLED waits for managed stop. Late decision cannot revive run. |
| F005-SW-005 / F005-SYS-005 | Publish/download and compare independent SHA-256 and full provenance. Try application metadata/content mutation and concurrent direct S3 conditional PUT with differing bytes for one key. One writer wins; original published object remains unchanged and retrievable. An unconditional overwrite must not alter a published identity through supported application paths. |
| F005-SW-006 / F005-SYS-006 | Inject failure before/after object write, verification, metadata commit and response; restart/replay identical key then changed bytes. No visible incomplete entry, no dangling successful reference, one published logical identity; changed bytes conflict. |
| F005-SW-007 / F005-SYS-007 | Query each filter and intersections over both projects, tags and incomplete publications. Compare expected fixture membership and selected downloads; unknown identity is explicit absence. |
| F005-SW-008 / F005-SYS-008 | Run all gate outcomes, missing artifact/digest, malformed result, exception and timeout. Inspect bound manifest/reason/version; error results block. Mutate each binding as in procedure 4. |
| F005-SW-009 / F005-SYS-009 | Execute procedure 4 truth table including mixed gates; inspect persisted release transaction and continuation count. Final human review remains required for representative PASS. |
| F005-SW-010 / F005-SYS-010 | Submit every decision, spoof actor/time, omit reason/credentials and mismatch binding/version. Inspect trusted identity/service time/reason/exact binding; invalid request leaves review pending. |
| F005-SW-011 / F005-SYS-011 | Execute procedure 3 with concurrent decisions, lost responses and restart; inspect unique decision, transition and outbox identities and deterministic replay/conflict. |
| F005-SW-012 / F005-SYS-012 | Apply each mutation in procedure 4 separately. Supported scope/parameter/artifact/tool-configuration correction rebinding creates a new immutable same-template revision with fresh gate/review. Trusted changed-workflow/gate fixtures or new runs demonstrate genuinely new bindings/evaluations/reviews that refuse prior authorization. Separately, forbidden same-run template mutation is refused unchanged and unavailable pinned package blocks without latest substitution. |
| F005-SW-013 / F005-SYS-013 | Reject a separate run and verify no successor. Execute correction procedure 2, inspect linked requesting decision and history, reject old-review approval. |
| F005-SW-014 / F005-SYS-014 | Exercise every UI action in shared procedure, validation errors and evidence display; compare server persistence before deciding. |
| F005-SW-015 / F005-SYS-015 | Repeat every shared action via MCP against matching fixtures; compare IDs/domain results/auth denial, invalid approval and replay. No separate MCP bypass. |
| F005-SW-016 / F005-SYS-016 | For each runtime/skill/StrictDoc/Beads adapter inspect structured status/data/logs/exact artifact references on success, failure and malformed output; malformed cannot complete successfully. |
| F005-SW-017 / F005-SYS-017 | Execute an actual local fixture executable consuming skill bytes and an artifact, verify captured argv/scope/input refs/output bytes. For SYS additionally use the operator-configured installed agent runtime and selected existing skill. Record executable/version/config digest and real exit status; exercise nonzero exit, timeout and process cancellation. A mocked runtime is insufficient. |
| F005-SW-018 / F005-SYS-018 | Invoke installed StrictDoc against valid/invalid disposable documents and Beads against a disposable tracker. Capture tool configuration/request/exit/structured results/output refs; missing executables or malformed output fail explicitly. |
| F005-SW-019 / F005-SYS-019 | Repeat versioned Python/pytest PASS/FAIL/HUMAN_REQUIRED inputs, compare classifications/bindings/diagnostics and reject an unexecuted agent claim of PASS. |
| F005-SW-020 / F005-SYS-020 | Inspect actual OSS service identities and separate application/Prefect PostgreSQL persistence and S3 content location. Disable external orchestration access; run and restart. Compare records and bytes in each designated store. Test the selected SeaweedFS digest's real conditional PUT concurrency, missing object and digest mismatch, not an in-memory S3 stub alone. |
| F005-SW-021 / F005-SYS-021 | Inspect mounts and one environment surface; perform isolated clean install then recreate containers with volumes intact. Recover same workflow/review/artifacts; inspect for embedded credentials without publishing them. |
| F005-SW-022 / F005-SYS-022 | Exercise absent/invalid/valid credentials across every UI/API/MCP/search/download read and mutation, including content paths and actor forgery. Verify no data leakage/state change on denial and trusted actor on valid decisions. Deny missing/invalid browser CSRF, rejected Origin and runtime-task credentials at decision service; verify private service/admin ingress has no anonymous alternate route. |
| F005-SW-023 / F005-SYS-023 | Inspect dependencies/workspace separation and run with no HA route or credentials. Compare redacted before/after household runtime/configuration fixtures and monitored egress; no HA call or write. Do not test a real actuator. |
| F005-SW-024 / F005-SYS-024 | Execute both complete twice-restarted journeys and interruption/replay procedure. Traverse run→task→artifact→gate→decision provenance and inspect final UI/MCP outcome, checksums and effective dispatch counts. |
| F005-SW-025 / F005-SYS-025 | Attempt terminal success with PASS alone, undecided HUMAN_REQUIRED, rejected evidence, stale approval and FAIL+approval. All refuse; only current approval with satisfied gates permits one success. |
| F005-SW-026 / F005-SYS-026 | Render full journey and success/failure/pending/stale-validation fixtures in PL/EN/DE; compare actions, meaning, message completeness and unchanged persisted IDs/raw states. |

Additional `F005-STATIC-DEPLOY` inspects planned Compose, pyproject, environment
example, workspace and adapter defaults for OSS/local separation, all durable
mounts and configuration settings without secret values. `F005-STATIC-LOCALES`
compares locale key sets and stable-state usage. `F005-UNIT-BOUNDARIES` exhaustively
checks the timeout boundary, binding mutation and gate/decision truth table using
a controlled clock and no external processes. Qualification combines the complete
SW fixture journeys and actual software-service versions; no SYS verdict is implied.

## Human stakeholder validation

Hania records actual human observations and the human's explicit acceptance,
rejection or unresolved concern against each case. The human sees candidate,
project, evidence and pending decision before acting; an agent cannot supply this
acceptance on their behalf. Use the authorized isolated target and restore it
after the journey.

| Case | Human procedure and expected observation |
| --- | --- |
| F005-STK-001 | Submit scoped work, leave the client, return after the two pending-review restarts and recognize the same progress and undecided review. |
| F005-STK-002 | Find outputs by every filter and intersection, download and independently compare checksum/provenance; retrieve an earlier unchanged correction revision after restart. |
| F005-STK-003 | Perform approve, reject and corrections on separate fixtures, inspect bound evidence and reason; observe blocked FAIL/stale approval, mandatory final approval and preserved correction history. |
| F005-STK-004 | Create/inspect in UI then inspect/cancel through authenticated MCP and compare persisted state; inspect authorization failures with no disclosed run data. |
| F005-STK-005 | Follow one complete real-runtime, skill, StrictDoc and Beads workflow from declared inputs through captured outputs and artifact references; explain any failure from recorded results. |
| F005-STK-006 | Start the isolated single-host platform using the authorized environment, finish a workflow without HA access and retrieve only the selected logical project's results using filters. Logical projects are organizational filters, not multi-tenant authorization domains. |

## Evidence and completion

Keep observations outside these approval-pinned files. Each execution record
contains case ID, requirement UIDs, approved specification/plan hashes, exact
tested commit and candidate/dependency digests, timestamp, command/selector or
manual step, environment/tool versions, configuration fingerprint, fixture inputs,
expected/observed results, exit status, verdict and durable redacted artifact link.
Target records additionally identify authorization, target alias and restoration
result. Include independently computed artifact/manifest hashes, review/decision/
transition IDs and service restart timestamps where applicable. Runtime CLI evidence
includes installed executable/version, configuration/skill digests and captured
exit/output references. Never attach credentials or raw private configuration.

Irena consolidates separate software qualification, SYS and human stakeholder
results for the same candidate. Missing checks, skipped required tests, unavailable
dependencies, failed restoration or mismatched digests are failed or blocked, never
PASS. A later candidate or relevant configuration change requires assessing and
rerunning affected evidence before acceptance. Planning completion demonstrates
coverage and reviewable procedures only; execution and final human acceptance
remain behind their applicable approval gates.

This English engineering guide has no translated counterpart. Runtime PL/EN/DE
parity is explicitly covered by the locale cases; no runtime translations are
changed by this planning artifact.
