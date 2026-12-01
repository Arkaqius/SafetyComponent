# Research: local AI workflow orchestrator

This planning research supports `sc-ib1` and the approved [feature brief](spec.md)
and [requirements](requirements.sdoc). Research date: 2026-11-30. These are design
decisions and compatibility inputs, not claims of implemented behavior. The
approved requirements revision is
`a2a3fe1c3911b12465534eecc1e6676330e5e3dc8635288917be32e4c537597e`.

The associated StrictDoc decisions are [architecture.sdoc](architecture.sdoc),
`F005-ADR-001` through `F005-ADR-007`. Interface details belong to the plan's
contracts and data model; executable acceptance procedures belong to quickstart
and verification artifacts.

## Existing boundaries and product layout

The repository currently has an AppDaemon backend and React/Vite frontend.
`backend/config/system_config.yml` and
`backend/config/user_config.example.yml` configure household component policy
and installation inputs, respectively. Their schema is not an orchestrator
configuration source. The existing provider tests and frontend source establish
an existing household application, not an implementation of this new platform.
No private installation values are reproduced here.

Choose a separate `orchestrator/` subtree with `backend/`, `frontend/` and
`compose.yaml` as implementation destinations. These paths are design outputs
to be created after plan approval. Separate services, credentials, workspaces,
dependencies and migration histories preserve older household installations
without changing MQTT topics, Home Assistant entities, actuator behavior or
the existing package. This resolves layout without introducing a repository
migration (`F005-ADR-001`).

## Compatibility baseline

| Component | Planning choice | Candidate qualification |
| --- | --- | --- |
| Python | 3.12 | Resolve and lock the complete backend dependency set in its own environment. |
| Application | FastAPI, Pydantic 2, SQLAlchemy 2, Alembic, psycopg 3, boto3 | Import/startup, migration, transaction and S3 contract tests against actual locked versions. |
| Orchestration | Prefect OSS 3; reviewed release 3.6.17 | Same exact client/server version; deployment dispatch, failure, cancellation and restart smoke tests. |
| MCP | FastMCP 2; reviewed release 2.14.5, MCP SDK 1.x | Explicit compatible patch lock; authenticated HTTP mount and shared lifespan tests. |
| Metadata | PostgreSQL, separate databases/users for app and Prefect | Pin a supported major/patch image and digest; test each migration and volume recreation. |
| Artifact content | SeaweedFS 4.56 S3 gateway | Pin image digest; concurrent create-only PUT and restart/digest tests. |
| Presentation | Separate React/TypeScript/Vite application | Strict typecheck, lint, formatting, unit/browser tests and build; locale parity. |

The [Prefect 3.6.17 release](https://pypi.org/project/prefect/3.6.17/)
supports Python 3.12. Its
[versioned dependency declaration](https://github.com/PrefectHQ/prefect/blob/3.6.17/pyproject.toml)
allows SQLAlchemy 2 and Pydantic 2. The
[FastMCP 2.14.5 declaration](https://github.com/PrefectHQ/fastmcp/blob/v2.14.5/pyproject.toml)
requires Python 3.10 or newer and MCP SDK below 2. This gives a plausible
intersection for Python 3.12; it is a source-based compatibility inference,
not an executed resolver or runtime qualification result. Keep FastMCP on the
reviewed major instead of resolving an unbounded latest package. Lock refresh
may select compatible patched releases during implementation, recording the
result and rerunning the listed contract tests. No container digest or full
dependency lock has been fabricated at planning time (`F005-ADR-001`).

## Prefect durability, human review and retries

The [Prefect flow-run API](https://reference.prefect.io/prefect/flow_runs/)
distinguishes a pause, which blocks execution, from suspension, which stops
execution and later reschedules a deployed flow with persisted results.
Neither API makes a database review transaction atomic with continuation.
Use completed short execution segments and a durable application review
checkpoint, then launch the next segment through a transactional outbox
(`F005-ADR-002`). Suspension remains a considered alternative, not the chosen
human-review implementation.

The [deployment API](https://reference.prefect.io/prefect/deployments/flow_runs/)
accepts an idempotency key to deduplicate flow creation. Use the committed
transition ID for that key. Keep an application uniqueness constraint and
execution lease because flow creation deduplication alone does not protect
each downstream side effect. A dispatcher crash after Prefect accepted a
request but before application acknowledgement must reconcile using the same
key. Never create a new logical transition merely because the acknowledgement
was lost.

[Prefect task documentation](https://docs.prefect.io/v3/concepts/tasks)
describes client-side orchestration with batched state updates and eventual
consistency. Therefore, UI/MCP reads and gate/review transitions use application
PostgreSQL rather than a Prefect task-status query as their authority. Store
Prefect identifiers for diagnosis and reconcile discrepancies explicitly.
Task dependencies do not substitute for transactional evidence checks.

[Prefect retries](https://docs.prefect.io/v3/how-to-guides/workflows/retries)
provide configurable retry counts and delays. Normalize application settings
as total attempts, including the first; avoid multiplying retries at flow,
task and process layers. Application records enforce the finite attempt budget
and retry-not-before timestamp across restarts. A managed subprocess supervisor
enforces timeout at elapsed time greater than or equal to the configured limit
and stops/reaps its process group, since marking a Prefect task timed out is
not proof that an external command stopped (`F005-ADR-005`). Use an injected
clock for exact timeout-boundary tests and persisted timestamps plus ownership
reconciliation across worker restart. Replayed work cannot overwrite completed
logical outputs. Exactly-once arbitrary external agent execution is not assumed.

## Immutable artifact publication and local S3 selection

Choose SeaweedFS rather than assuming every S3-compatible product implements
atomic conditional PUT. The official
[conditional-operations documentation](https://github.com/seaweedfs/seaweedfs/wiki/S3-Conditional-Operations)
describes atomic conditional operations, and
[release 4.56](https://github.com/seaweedfs/seaweedfs/releases/tag/4.56)
is published with S3 fixes. These official sources establish an actively
available open-source candidate on the research date; they do not prove a
particular image configuration passes the application's race tests.

The [S3 conditional-write contract](https://docs.aws.amazon.com/AmazonS3/latest/userguide/conditional-writes.html)
uses `If-None-Match: *` for create-only publication. Apply that operation through
boto3 to content-addressed keys. A separate preliminary HEAD is not an atomic
create-if-absent operation. On precondition failure, fetch and verify the stored
bytes; on transient/conflict failure, retry within the publication policy while
preserving the logical identity. Always compute SHA-256 independently of ETag.

Reserve a stable artifact identity under a unique logical publication key
containing project/run/task/input revision/output slot. Attempt numbers do not
change the logical output. Persist an immutable metadata fingerprint. Store and
retrieve-verify the object before committing catalog visibility as PUBLISHED.
Recovery retries the same reservation after object or database failures;
existing verified bytes can finish publication, while changed bytes or metadata
are a conflict. Only PUBLISHED rows are searchable. This order allows recoverable
orphans without exposing catalog records referencing unverified content
(`F005-ADR-003`).

Application policy prevents overwrite/delete of published artifacts, and the
store is private with credentials withheld from runtime processes. This is
application-level immutability within the approved trusted-local environment;
an administrator with storage credentials can damage data, which retrieval
verification must detect. Object Lock or disaster recovery would be separate
scope. Qualify simultaneous create-only writes, retry after every storage
boundary, metadata conflict and digest mismatch against the pinned SeaweedFS
candidate before treating the storage decision as validated.

## FastMCP authentication and UI equivalence

Use curated FastMCP tools and REST handlers calling the same application
services (`F005-ADR-004`). The versioned
[FastMCP/FastAPI integration guide](https://github.com/PrefectHQ/fastmcp/blob/v2.14.5/docs/integrations/fastapi.mdx)
supports `http_app()` mounting and requires combined application/MCP lifespan
management. Do not infer authentication inheritance from FastAPI dependencies
on ordinary routes.

The official [authentication guide](https://gofastmcp.com/servers/auth/authentication)
distinguishes HTTP bearer authentication from STDIO execution-context security
and permits gateway enforcement when direct server access is prevented. The
chosen Basic boundary is an outer ASGI wrapper covering static UI, API,
artifact downloads and MCP. It supplies a trusted operator principal to each
tool invocation; no caller-supplied actor value is authoritative. MCP clients
configure a Basic Authorization header explicitly. Native bearer/OAuth
discovery is not promised by this baseline.

Expose a same-origin browser application, check Origin on browser mutations,
and keep all internal service ports private. Missing/invalid credentials must
fail before data access or mutation, including mounted app paths. Use loopback
binding for the default local HTTP surface; transport protection is needed
before remote exposure. Authentication, decision conflicts, cancellation and
download parity are integration cases using both transports, not assumptions
from sharing code.

## Evidence, corrections and representative workflow

The registered versioned Python template defines scope, runtime work,
publication, deterministic checks, review and final acceptance. The UI/MCP
selects the template and parameters; arbitrary workflow construction is not
part of this design. A run remains bound to its template version.

Canonical evidence includes immutable input revision, tool/skill/gate versions
and sorted artifact identities/digests. Gate results and human decisions refer
to its binding hash and review version. Serialize decision and cancellation
under the same run lock. An identical idempotency replay returns its original
result; conflicting payload, stale binding or stale review version is refused.
Commit the audit record and successor transition together (`F005-ADR-006`).

PASS and HUMAN_REQUIRED both lead to mandatory final human review in the
representative template. FAIL forbids approval but permits rejection or a
correction request. Exhausted task execution ends FAILED, distinct from a
completed deterministic evaluation reporting FAIL. A correction request creates
one linked revision in the same run, retains history and requires new
evaluation/approval. Rejection ends REJECTED. Final approval atomically records
QUEUED and a finalization outbox event. Its finite segment rechecks the current
approval, evidence and cancellation before committing COMPLETED; it does not
rerun previous tasks or republish their outputs.

Supported correction inputs replace scope, parameters, input artifacts or
tool-profile references where the pinned template schema permits them. They
create a new immutable input revision and fresh evaluations/review. Template
and gate code/version cannot mutate in place; changed registered versions
require a new run. Acceptance must prove both positive supported rebinding and
cross-binding isolation for genuinely different workflow/gate versions, rather
than treating refusal of every input change as sufficient verification.

## Adapters, presentation and verification ownership

Configure the operator's installed runtime executable and argument vector;
do not mandate a model vendor. Bind trusted skill content by version/digest,
record actual tool invocations and require a real command to consume scope,
skill and artifact input during acceptance. Use separate StrictDoc, Beads and
Python-gate adapters with a common structured result contract. Missing tools,
malformed responses and failed processes produce explicit failure. Agent prose
cannot assert PASS in place of configured deterministic execution
(`F005-ADR-005`).

The separate UI uses Polish as its primary operator language with equal-key
English and German translations. Keep raw states and identities unchanged.
Display authoritative application state and review rationale, including failed
gate, stale decision and correction history (`F005-ADR-007`).

Jurek owns static, unit, integration and qualification verification in local or
simulated software environments. Hania owns system and stakeholder acceptance
on an explicitly authorized isolated deployment target. Record the candidate,
target alias, allowed restart/fault actions and restoration conditions before
those checks. Exercise two retained-volume restarts on each approve and
correction path and preserve exact artifact identities and checksums. The
[release workflow](../../RELEASE_WORKFLOW.md) supplies candidate/authorization
and evidence-separation rules; household promotion is not a feature requirement.

## Resolved questions and residual qualification work

Layout, runtime integration boundary, local-store product, HIL strategy,
publication order and shared authentication are resolved above. No required
behavior change or specification clarification is introduced. Exact dependency
locks, image digests, process-supervisor platform behavior and S3 race outcomes
remain implementation qualification work with defined evidence, not unresolved
product choices. No performance threshold has been added; polling intervals,
concurrency, page sizes and upload caps remain tunable engineering settings.

English is the source language for these technical artifacts. Runtime locale
parity is a planned verification obligation; this research creates no UI strings.
