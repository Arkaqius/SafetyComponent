# Application, HTTP, MCP and UI contracts

Contract version 1 for [the plan](../plan.md) and
[data model](../data-model.md). Shared application services own authorization,
validation, idempotency and transitions (F005-SYS-014/015/022). Transport handlers
must not implement separate gate or review policy.

## Common transport rules

JSON request/response fields use snake_case; identity fields are UUID strings.
UTC timestamps use ISO 8601 with timezone; raw enum codes remain untranslated.
Reject unknown input fields. Artifact references contain id, sha256 and
size_bytes. Errors contain code, message_key, details and request_id; localized
display text is derived from message_key. Secrets and stack traces are excluded.

HTTP surfaces, including static assets, API, MCP and artifact content, share an
outer ASGI Basic authentication boundary. Same-origin UI requests use browser
authentication; the application does not put passwords in frontend bundles or
localStorage. All mutation requests require explicit JSON content type. Browser
mutations also require a session-bound CSRF token and accepted Origin; CORS is
disabled. Trusted tool clients authenticate explicitly and use the same domain
identity. Actor fields supplied in decision bodies are rejected.

Only the authenticated application ingress is published, bound to loopback by
default. Prefect, PostgreSQL, S3, storage administration and worker endpoints
stay on the private Compose network with credentials configured; no anonymous
alternate path may expose run data or bypass decisions. Remote access needs a
separately configured TLS endpoint. Runtime processes receive required scoped
inputs, not operator decision credentials or database administration access.

Mutation header `Idempotency-Key` is a client-generated UUID. MCP supplies the
same value in `idempotency_key`. Persist request fingerprints over operation and
canonical validated input, scoped to authenticated principal. Same key/input
returns the recorded resource/outcome, even after response loss. Same key with
different input returns `IDEMPOTENCY_CONFLICT`. A second key cannot bypass
review revision uniqueness. Idempotency records are retained with the run.

HTTP errors: 401 invalid/missing credentials; 403 unauthorized origin or CSRF;
404 absent resource; 409 state/version/binding/idempotency conflict; 422 invalid
scope/schema/unsupported verdict; 503 unavailable dependency before acceptance.
After durable submission, dependency failures appear in run state/diagnostics,
not as a fictitious failed submission that encourages duplicate runs.

Pagination uses opaque cursor and limit (default 50, maximum 200), stable order
by created_at/id and `next_cursor`. Logs use append sequence cursors. No response
may imply an incomplete publication is a published artifact.

## Operations

Paths below are relative to `/api/v1`; MCP is mounted at `/mcp` using Streamable
HTTP. Operations map directly to shared services; MCP domain errors use the same
code/details in a structured error result.

| HTTP operation | MCP tool | Input and observable result |
| --- | --- | --- |
| GET /session | No separate tool; authenticated context supplies identity | actor_id and session-bound CSRF token for browser mutation requests. |
| GET /templates | list_workflows | Registered id/version, display_name, parameter_schema, gates and review-point summaries. No arbitrary code upload. |
| GET /projects | list_projects | Cursor page of project identity and name. |
| POST /projects | create_project | Nonblank name; returns stable project id. |
| POST /runs | start_workflow | project_id, template_id, template_version, scope, parameters, input_artifact_refs; returns run_id, revision_id, state, state_version and input_binding_sha256. |
| GET /runs | list_runs | Optional project_id/state plus cursor; same persisted status as UI. |
| GET /runs/{run_id} | get_run | Run, revision, segment/stage/task/attempt summaries, gate verdicts, pending review and diagnostic references. |
| GET /runs/{run_id}/logs | get_run_logs | after_cursor, limit and optional task_id; records plus next_cursor. |
| POST /runs/{run_id}/cancel | cancel_run | reason; returns current cancellation/terminal state and state_version. |
| GET /artifacts | search_artifacts | project_id, run_id, task_id, type, tags, cursor; only complete publications. |
| GET /artifacts/{artifact_id} | get_artifact | Immutable metadata, digest, provenance and content reference. |
| GET /artifacts/{artifact_id}/content | download_artifact | Authenticated streaming HTTP content; MCP returns metadata plus authenticated content URL, never an unauthenticated storage URL. |
| GET /reviews/{review_id} | get_review | Current state/version/binding, evidence list, gate results/reasons and allowed actions. |
| POST /reviews/{review_id}/decisions | submit_hil_decision | expected_version, expected_binding_sha256, outcome, reason, optional correction_inputs; returns decision_id, actor_id, decided_at, reviewed binding and resulting run/revision references. |

The MCP content URL is an application URL requiring the same authentication;
the client can retrieve it over HTTP. Inline base64 for arbitrary artifacts is
not the download contract. No public object-store address or local filesystem
path is returned. Download spools and verifies bytes before sending a successful
content response; detected corruption fails visibly and cannot become valid
evidence. Range downloads are excluded from contract version 1.

Browser session context is integrity-protected by a signed HttpOnly SameSite
cookie, Secure when HTTPS is configured. The session endpoint returns the CSRF
token for the `X-CSRF-Token` mutation header; rotate with session renewal. It
does not replace Basic authentication. MCP clients with explicit Authorization
and no browser Origin are not required to manufacture a browser CSRF session.
Successful creates return 201, accepted run/cancel commands 202, reads and
recorded decision/idempotent replays 200; resource identities carry the contract.

Combined artifact filters use AND. All supplied tag values must match (AND
within tags). Metadata contains sorted unique tags. Empty filters list all
published records visible to the configured operator. Pagination yields exact
matching sets; two projects sharing tags do not merge provenance.

Template parameters are validated against the registered version's schema.
Input references must resolve to published artifacts in the selected project
with matching digests. Client-supplied code, executable paths and arbitrary
shell strings are never accepted as workflow definitions through these routes.

## Gate and human decision rules

Evaluation returns verdict PASS/FAIL/HUMAN_REQUIRED, nonblank reason, input
binding, definition version and diagnostic artifact references. Exceptions,
timeouts, malformed results, absent evidence and digest mismatches block as
FAIL with diagnostic detail. An agent's success assertion is not a gate result.

The representative workflow always creates a review, even for PASS. Review
creation freezes its evidence manifest and exposes its digest and version.
Allowed pending-review outcomes are APPROVE, REJECT and REQUEST_CORRECTIONS.
APPROVE requires all deterministic checks to be PASS or explicitly HUMAN_REQUIRED
and a current binding. Any required FAIL removes APPROVE from allowed actions
and server-side approval returns `GATE_FAILED` (409). Rejection and correction
remain available to resolve failed evaluations.

The human uses operator credentials directly or explicitly directs a trusted
tool client to submit the decision. Agent-runtime task credentials cannot call
the decision service. Authentication identifies the configured operator; the
system does not claim cryptographic proof that a biological person clicked.

The server assigns actor and time, requires a nonblank reason, checks both
expected fields and records one effective decision. Stale input returns
`REVIEW_STALE` with current review reference; already decided conflicting
requests return `REVIEW_DECIDED`. An identical replay returns the original
decision, without re-enqueueing work. Terminal cancellation prevents decisions.

An approval queues one finalization segment; correction creates one new revision
linked to the decision and queues one work segment; rejection ends the run as
REJECTED. Inputs, artifacts, tests and review are evaluated afresh for corrections.
See [transition model](../data-model.md) for cancellation and decision races.

For REQUEST_CORRECTIONS, the reason is also versioned correction instruction
input to the next agent invocation. Optional correction_inputs supplies complete
replacement scope, parameters, input_artifact_refs or selected tool-profile
references where the pinned template schema permits them; omitted values inherit
from the previous revision. Validate the replacement before consuming the review;
invalid corrections leave it pending. Other outcomes reject correction_inputs.
The operator may supply these values through the review form or MCP; this is
parameter editing, not workflow code editing. Any changed binding requires fresh
gates and a new review. The previous approval cannot authorize the new revision.

Template/gate code and the selected template version cannot mutate in place.
Unavailability or a digest change blocks continuation until the exact package
is restored; adopting changed code creates a new run. Tests attempt each bound
input change and verify refusal of old authority; supported same-template input
changes additionally prove new revisions and evaluations are created. A trusted
fixture also evaluates genuinely different workflow/gate bindings and verifies
that earlier results and approvals cannot authorize them. No silent workflow
migration API is provided.

## Operator UI

Screens: project/run creation, run list, run detail and human review. Creation
selects a registered template/version and renders its parameter schema plus
scope. List/detail show raw-state meanings, stage progress, attempts and logs,
artifact metadata/content links and current review. Review shows exact evidence,
gate reasons, nonblank decision reason and allowed actions before submission.

Polling survives navigation and browser closure; pending review after service
restart is discovered from persisted state. Empty, loading, dependency-error,
stale-review and submission-pending states have distinct localized messages.
Disable repeat submit while pending, but rely on server idempotency for safety.
Refetch on 409; never silently apply a decision to refreshed evidence.

Polish is default; Polish/English/German message keys have equal coverage.
Persist identities and raw state codes without translation. Use labelled form
controls, keyboard-operable actions, visible focus, readable error descriptions
and status text that does not rely on color alone. UI tests exercise the same
decision payloads and error codes as MCP contract tests.
