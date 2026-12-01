# Feature brief: Local AI workflow orchestrator

- **Feature**: 005-agent-workflow-orchestrator
- **Branch**: `mvp/orchestrator`
- **Created**: 2026-11-30
- **Status**: Requirements accepted for planning on 2026-11-30
- **Work item**: `sc-1wx` (specification stage)
- **Requirements**: [StrictDoc requirements](requirements.sdoc)

## Scope and assumptions

An operator needs to submit a bounded task to an AI agent, inspect its outputs
and test evidence, and decide whether to accept, reject or request corrections.
The platform keeps that work recoverable while execution continues in the
background or waits for a human decision.

The source is the user's MVP scope and restart acceptance scenario supplied on
2026-11-30. This is a separate product hosted temporarily in this repository at
the user's request. It reuses development skills and integration experience from
SafetyComponent. It does not acquire household safety responsibilities or change
existing Home Assistant behavior. No existing HARA, SYS or SSRD requirement is
allocated to this feature; its own stakeholder, system and software requirements
use the `F005` namespace in [requirements.sdoc](requirements.sdoc).

Included: task and scope submission, background execution and stage supervision,
bounded retries and timeouts, cancellation, durable state, published artifact
discovery and retrieval, evidence-bound quality gates, human decisions and
correction cycles. The operator interface and tool clients expose the same
application behavior. Initial adapters cover one installed agent runtime,
existing skills, requirements-document validation and durable work tracking.

The user's technology selections are binding constraints recorded in StrictDoc:
Prefect OSS, PostgreSQL, Python workflows and pytest checks, local S3-compatible
storage, FastMCP and Docker Compose. They are scope inputs rather than claims
about existing implementation. Product choices within those constraints belong
to the planning stage.

Assumptions for this baseline:

- One local host, one configured environment and one configured human operator
  identity; multiple logical projects can organize work. Credentials identify
  the decision maker. Delegated tool calls cannot invent another human identity.
- One installed agent runtime is configured by the operator. No specific model
  vendor, subscription, bundled model or runtime vendor is selected here.
- The first workflow is scope, agent work, artifact publication, tests, gate and
  human review, with repeatable correction cycles. A visual workflow builder,
  arbitrary user-defined graphs and multi-agent scheduling are outside the MVP.
- Workflow definitions are versioned Python templates maintained in the
  repository by a developer or an agent. UI/MCP selects a registered template
  and supplies scope and parameters. Gate definitions and human review points
  belong to that template; execution creates gate evaluations and pending human
  review requests automatically. A run remains bound to its template version.
- A `FAIL` blocks acceptance. `PASS` still reaches human review for this workflow;
  `HUMAN_REQUIRED` requests judgment rather than proving success. Missing or
  invalid evidence cannot become `PASS`.
- Rejection ends the run; requesting corrections creates a new revision in the
  same run. Scope changes, evidence changes and relevant execution or check
  version changes require re-evaluation and a new human decision.
- Published outputs and audit history are retained for the acceptance exercises.
  Automatic retention cleanup, backup/disaster recovery, host or volume loss,
  high availability, production multi-tenancy and external deployment are outside
  this scope. Recovery covers service restarts with persistent volumes intact.
- Existing skills are trusted local inputs, identified by version or content
  digest. Sandboxing hostile code and managing external irreversible effects
  are outside this MVP; retries do not imply exactly-once agent execution.
- Documentation uses English under repository governance. Operator-facing text
  follows Polish UI and English/Polish/German runtime translation parity rules.

### Key entities

| Entity | Meaning |
| --- | --- |
| Project | Stable grouping used to organize orders and filter artifacts. |
| Order and scope revision | Operator intent and its immutable versioned input snapshot. |
| Run, stage and attempt | Execution identity, progress and bounded retry history. |
| Artifact | Stable published identity, immutable bytes, digest and discovery metadata. |
| Evidence manifest | Exact input, output, skill/runtime and check versions evaluated together. |
| Gate result | Verdict and explanation tied to the evaluated manifest. |
| Human decision | Authenticated actor, timestamp, reason, outcome and reviewed manifest. |
| Adapter invocation | Structured request and response with artifact references and outcome. |

## User scenarios

### US1 · Submit and supervise a task · P1

An authenticated operator submits a project and scope, receives a stable run
reference and follows stage status and logs while the agent works in the
background. The operator can leave and return to the same run.
Requirements: `F005-STK-001`, `F005-STK-004`.

- Given valid scope, when submitted, the order and initial revision are visible
  and execution can proceed without keeping the browser open.
- Given malformed scope or unavailable runtime, submission or execution exposes
  an actionable error rather than showing successful work.
- Given a stage failure, timeout or cancellation, the operator can distinguish
  the outcome, inspect attempts and see why later stages did not proceed.

### US2 · Inspect and retrieve published work · P1

The operator finds outputs by project, run, task, type and tags, then retrieves
the exact bytes used as evidence. Requirements: `F005-STK-002`.

- Given published artifacts, individual filters and combined filters locate
  only matching records and their stable references.
- Given an existing reference, retrieval yields the published bytes and digest;
  publishing corrections leaves the earlier result retrievable and unchanged.
- Given a publication interrupted between storing bytes and registering metadata,
  retry exposes one complete logical publication or a visible failure, never a
  successful catalog entry pointing to absent or unverified content.

### US3 · Evaluate evidence and decide · P1

The operator inspects test results, gate rationale and the exact evidence set
before choosing approval, rejection or corrections.
Requirements: `F005-STK-003`, `F005-STK-004`.

- Given passing tests and current evidence, approval records the authenticated
  actor, time, reason and evidence set and completes the run.
- Given `FAIL`, approval is refused. Given `HUMAN_REQUIRED`, execution waits for
  a recorded decision; rejection ends the run without successful acceptance.
- Given a correction request, the next cycle keeps earlier artifacts and
  decisions and produces newly evaluated evidence for another review.
- Given changed inputs or evidence, an older approval cannot accept the new
  revision. Concurrent conflicting decisions and duplicate submissions cannot
  cause two transitions from the same pending review.

### US4 · Resume after restart without duplicate outputs · P1

The operator returns to a run waiting for review after services restart with
their persistent data intact. Requirements: `F005-STK-001`, `F005-STK-002`,
`F005-STK-003`, `F005-STK-006`.

- Given a pending review, restart retains the run, published references, gate,
  evidence and pending decision. A new authenticated session can decide it.
- Given approval after restart, the run completes without republishing existing
  logical outputs. A replayed decision does not resume a second continuation.
- Repeat the restart exercise for a correction request: the next revision starts
  once, earlier results remain intact and obsolete approval is unusable.

### US5 · Use existing capabilities through tools · P1

An authenticated client starts work, checks status, cancels, discovers and
retrieves artifacts and submits human decisions through tools. The same rules
and outcomes apply in the operator interface.
Requirements: `F005-STK-004`, `F005-STK-005`.

- Given the same run and evidence, either channel reports the same stage and
  enforces the same gate, stale-decision and identity rules.
- Given configured runtime, skill, requirements validator and work tracker,
  each adapter exchanges structured inputs and results with artifact references.
- Given missing credentials, malformed adapter output or a failed dependency,
  access is refused or an explicit failure is recorded; no success is inferred.

### Exceptional conditions

Acceptance includes exhausted retries, timeout at its configured boundary,
cancellation during agent work and during review, dependency unavailability,
digest mismatch, missing evidence, publication replay, changed gate definition,
conflicting human decisions and restart before or after a decision commit.
Artifact publication idempotency is distinct from repeating an agent's work;
historical attempt logs remain available for diagnosis.

## Success measures

The observable measures below are defined normatively, with verification methods
and acceptance thresholds, in [requirements.sdoc](requirements.sdoc):

- Operator completion of the full submit, inspect and approve journey and the
  reject and correction alternatives (`F005-STK-001`, `F005-STK-003`).
- Preservation of the same review and published artifact identities across
  restarts, including exactly one continuation of a decided review
  (`F005-STK-001`, `F005-STK-002`).
- Exact artifact retrieval, immutable history and correct results for all five
  discovery filters individually and in combination (`F005-STK-002`).
- No accepted stale decision, failed gate or conflicting second review outcome
  in the negative acceptance scenarios (`F005-STK-003`).
- Equivalent authorized outcomes across the operator interface and tool clients;
  explicit failures for invalid access and adapter failures
  (`F005-STK-004`, `F005-STK-005`).
- A local installation and service restart using persistent data without a
  household runtime dependency (`F005-STK-006`).

## Clarifications

### Session 2026-11-30

- Q: How are workflow definitions created and changed in the MVP? → A: Option A:
  versioned Python templates in the repository; UI/MCP selects a template and
  supplies parameters. Templates define gates and human review points; runs
  create their evaluations and review requests. The user selected A and
  authorized proceeding to planning in the same message.

No blocking clarification remains. Runtime selection, storage product, component
layout and concrete interfaces are planning decisions within the user-selected
constraints. Implementation follows the separate plan approval gate.
