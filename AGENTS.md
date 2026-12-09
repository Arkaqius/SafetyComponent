# Project Agent Instructions

These instructions apply to the entire `SafetyComponent` repository. User and
system instructions take precedence. A nested `AGENTS.md`, if introduced later,
may add rules for its own directory but must not weaken the safety boundaries in
this file.

## Repository purpose

SafetyComponent is a Home Assistant safety-monitoring system composed of:

- an AppDaemon backend under `backend/`;
- a React/Vite frontend under `frontend/`;
- safety analysis and requirements under `docs/sys/`;
- feature architecture documents under `docs/features/`.

This file is the single contributor and agent workflow guide. Read it before
editing; follow linked procedures only when the task needs them.

Treat backend code, validated configuration, and automated tests as evidence of
implemented behavior. Treat HARA, SYS, SSRD, and feature architecture documents
in StrictDoc as the normative description of required behavior. Edit their
`.sdoc` sources and use the documented export to review trace links.

## Required documentation workflow

Always use the `technical-documentation` skill when creating, restructuring, or
reviewing repository documentation, including `AGENTS.md`,
README files, HARA, SYS, SSRD, and feature architecture documents.

For documentation work:

1. Classify the task as build or review and use brownfield mode by default.
2. Inventory the affected documentation and governance surfaces before editing.
3. Verify implementation claims against current code,
   `backend/config/system_config.yml`, `backend/config/user_config.example.yml`,
   any local ignored installation configuration, and relevant tests.
4. Preserve the existing docs-as-code layout unless a migration is explicitly
   requested.
5. Keep identifiers, requirements, links, examples, and configuration consistent
   across HARA, SYS, SSRD, feature documents, and README navigation.
6. Validate local links, Markdown tables, referenced paths, and commands after
   editing.
7. Report validation performed, remaining gaps, and language-parity status.

English is the source language for system, backend, requirements, architecture,
and contributor documentation. The frontend operator README and UI use Polish.
Maintain English/Polish/German parity for user-facing runtime translations.
Stable identifiers, paths, commands, and raw state codes remain
language-independent.

Normative safety documentation states what the system shall do. Do not put
development-phase commentary such as `Version 1`, `planned`, `not implemented`,
missing-provider notes, review blockers, or internal delivery problems into
requirements. Report implementation status separately in reviews, issues, or PR
descriptions.

BMAD is not part of this repository. Do not recreate BMAD directories, packages,
generated documents, workflows, or agent definitions unless the user explicitly
requests a new BMAD installation.

## Lean workflow

Use one agent in one chat by default. That agent reads the assigned Beads issue,
implements, tests, records evidence, commits and pushes when authorized, then
takes the next ready task. Do not spawn subagents, coordinators, reviewers or
parallel chats unless the user explicitly requests them for the current work.
Role names in existing tasks and plans describe responsibilities, not required
agent sessions. Apply this execution policy without rewriting stable task IDs,
dependencies, fingerprints or approval-pinned artifacts.
Legacy workflow-only reviewer splits do not create an additional approval gate.

Beads owns tasks, dependencies, owners, blockers, decisions and handoffs. Use
`bd ready`, `bd show <id>` and `bd update <id> --claim` (or `bd.cmd` on Windows).
Record a concise comment at a meaningful transition: ID, revision, result or
blocker, evidence reference and next action. Close only verified scope with
`bd close <id> --reason "<outcome and evidence reference>"`. Read the assigned
issue and relevant new comments on resumption. Agent Mail is not used.

### Work size and independent acceptance

Plan one task per coherent, independently observable outcome, rather than per
file, command or reviewer. Group related implementation and regression work;
split only for a real dependency, separate writer, permission boundary or useful
checkpoint. Prefer one acceptance batch for a complete contract or user journey.
Map every requirement and case to the batch and report individual failures;
batching must not hide missing cases or unblock unfinished prerequisites.

For contract work, the same agent derives expected results, counterexamples and
a reproducible baseline before implementation, then verifies the implementation
and relevant regressions. Report this as author verification, never independent
PASS. No separate tester or test-authorship review is required by default.
Preserve historical independent verdicts. If a normative requirement or release
gate explicitly requires independent or human acceptance, keep that verdict
pending until the specified person or independently authorized review provides it;
do not manufacture independence or spawn another agent to satisfy it.

Only when the user explicitly requests an independent reviewer, provide a fresh context:
Beads ID, input revision, approved requirements and interfaces, acceptance
question, case IDs, permitted files and evidence destination. Record expectations
before showing the implementation or peer opinions. Read relevant excerpts and
diffs first; expand only to resolve a specific question. Do not read old chats,
whole mailboxes or unrelated sources to recover task state.

### Working with Codex subagents

Role instructions live in [.codex/agents](.codex/agents). These are optional
specialists for explicit user requests, not a dispatch roster for routine work:

Read a specialist definition only when that specialist has been explicitly requested.

### Sharing decisions and evidence

Keep task state and handoffs in Beads, scope in `spec.md`, normative requirements
in `requirements.sdoc`, ADRs in `architecture.sdoc`, and design in `plan.md` and
`contracts/`. Keep case expectations in `verification.json` and procedures in
`quickstart.md`. Store runtime evidence outside approval-pinned artifacts.
Use one evidence manifest per accepted batch, with references to raw logs;
summarize the result once in Beads and link it from the final report.

Use the [evidence runner](docs/WORKFLOW_EVIDENCE.md) for repeatable local checks.
Reuse only successful results with matching input and environment fingerprints
and revision, after checking input coverage. Changed or unknown inputs require
a rerun. Required completion and release checks always execute afresh. A cached
result is a reused observation, not a new independent acceptance or human approval.

For the first three comparable accepted batches, record uncached input plus
output tokens, cached input separately, sessions, handoffs, repeated checks,
elapsed time and acceptance rework in Beads. Compare per accepted outcome;
target 30% less uncached input plus output without lost coverage or evidence.
Telemetry is not billing; do not claim savings before measuring.

### Bounded context and resumption

Read relevant excerpts and diffs; keep raw command output in local evidence and
return compact check summaries. Batch related checks. Do not reread unchanged
files, poll agents, repeat passing checks or produce duplicate status reports
without a concrete reason. Follow the host's required progress-update cadence.
Keep telemetry lightweight: collect available counters once per completed outcome,
not through repeated monitoring calls.

Before a context compaction, chat change or interruption, leave one short Beads
checkpoint: issue ID, branch/commit, changed files, decisions, checks and evidence
paths, unresolved failures, authorization boundaries and exact next action.
Resume from AGENTS.md, that issue and checkpoint, then inspect current git status;
do not reconstruct state from old chats or full logs. Compaction is a lossy context
summary, not durable project storage. Keep secrets out of checkpoints. Do not
silently change global Codex compaction settings.

Project Codex defaults live in [.codex/config.toml](.codex/config.toml): one
agent, medium reasoning and a 4000-token tool-output history budget. Host or
session overrides can take precedence; changing this file does not reconfigure
an already running chat. Do not truncate safety instructions with a document cap.
Use the [local RTK pilot](docs/WORKFLOW_EVIDENCE.md#rtk-output-pilot) for concise
exploratory command output. Required evidence checks retain raw logs and exit
codes through the evidence runner; filtered output alone is not test evidence.

## Spec Kit

The [workflow](.specify/workflows/speckit/workflow.yml) runs
`specify → plan → tasks → implement`. Keep human specification and plan approval
gates and deterministic revision/graph checks. Use the same single agent through
the active stage. Pass the feature directory explicitly; use an unused number
for a new feature. Do not resume a user-paused feature because its workflow changed.

### Validating requirements and architecture

```powershell
python -m pip install -r tools/requirements-strictdoc.txt
python tools/strictdoc_workflow.py requirements docs/features/<feature>
python tools/strictdoc_workflow.py architecture docs/features/<feature> --verification-plan
```

Use the [requirements](.specify/templates/overrides/strictdoc-requirements.sdoc)
and [ADR](.specify/templates/overrides/strictdoc-architecture.sdoc) templates.
Preserve published UIDs and review scope, HARA coverage, SYS-to-SW allocation,
interfaces and measurable acceptance. Changed approval-pinned inputs require
renewed review; workflow simplification does not approve product changes.

### Planning verification

Before plan approval write `verification.json` with `cases`, each containing a
stable `id`, `requirements`, `method` and observable `expected` result. Cover
every `STAKEHOLDER` requirement with `stakeholder`, every `SYS` with `system`,
and every `SW` with `static`, `unit` or `integration` cases. Procedures, test
selectors, inputs and authorized target conditions belong in `quickstart.md`.
Use case IDs in verification task descriptions and execution evidence.

### Executing Spec Kit tasks with Beads

The tasks stage registers the graph directly with
`python tools/register_speckit_tasks.py docs/features/<feature> --stdin` and
checks it with the same command using `--check` instead of `--stdin`. Stop on
failure. Select only ready tasks in the verified feature graph. Preserve direct
prerequisites and stable task IDs. Retry interrupted registration with the same
graph. Existing fine-grained tasks may share an acceptance batch, but remain
open until their own completion criteria pass. Repartition a registered graph
only through an explicit plan/graph revision with old-to-new IDs and evidence
links; never silently relabel unfinished work as completed.

For an existing-contract bug, record the requirement, revision and reproduction
in Beads, derive expected behavior independently, reproduce before the fix and
verify the fix plus relevant regressions. Changed required behavior returns to
specification and plan approval.

### Target verification and acceptance

The active agent owns author software verification in local or simulated environments.
The same agent may perform explicitly authorized system tests on real deployments, including
smoke, degradation, recovery and restoration. Record exact candidate, target,
configuration fingerprint, case/requirement IDs, expected and observed results,
and restoration outcome. Keep software evidence, system evidence and human
acceptance distinct. Simulations do not establish deployed behavior.

For releases and live actions use the
[release skill](.agents/skills/safetycomponent-release/SKILL.md),
[release workflow](docs/RELEASE_WORKFLOW.md) and
[verification/recovery runbook](safety_component/DOCS.md#verification).
Human authorization must cover the exact candidate, target, actions and time
window. Fault injection or restart exercises require an explicitly authorized
isolated target and agreed stop/restoration steps. Stop on failed or missing
required evidence; never infer permission from a local PASS.

### Exporting the safety documentation

Run `python tools/export_safety_docs.py` after installing the pinned StrictDoc
dependencies above. Review `build/strictdoc/html/index.html` for requirement
traces; the export also creates `build/strictdoc/json/index.json`.

## Always

- Inspect `git status` and the relevant source, configuration, and tests before
  changing files.
- Preserve unrelated user changes and keep edits scoped to the requested task.
- Use `rg` or `rg --files` for repository discovery.
- Use `apply_patch` for manual file edits.
- Preserve stable runtime identifiers, MQTT topics, entity IDs, raw state codes,
  fault names, and requirement IDs unless a coordinated breaking change is
  explicitly approved.
- Keep user-facing Home Assistant names friendly and localized while retaining
  stable technical identifiers for contracts and diagnostics.
- Add or update automated tests when a code change affects a safety contract.
- Keep external API integrations isolated by provider. Each provider owns its
  schema, polling lifecycle, cache, health, and contract tests; household safety
  policy belongs to the relevant Safety Component.

## Ask first

- Changing or removing stable runtime identifiers or configuration contracts.
- Executing live Home Assistant actions, deployments, or actuator tests.
- Deleting data or directories that the user did not explicitly place in scope.
- Rewriting unrelated documentation or code outside the requested feature.

## Never

- Commit secrets, tokens, credentials, private keys, or production `.env` files.
- Treat stale, unavailable, malformed, or failed provider data as positive clear
  evidence for an active safety condition.
- Claim deployed or implemented behavior from documentation alone.
- Trigger household routines or safety actuators merely to verify documentation.
- Reintroduce BMAD as an implicit dependency.

## Backend standards

- Use Python 3.10+ and type hints for signatures, attributes, and complex values.
- Follow PEP 8 naming conventions.
- Add purpose-oriented docstrings to public modules, classes, and functions.
- Group and order standard-library, third-party, and local imports.
- Prefer explicit, readable safety logic over terse constructs.
- The backend tests use the bundled AppDaemon Hass stub under
  `backend/tests/appdaemon`.

## Development setup

From the repository root, create and activate `.venv`, then install development
dependencies:

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r backend/requirements-dev.txt
```

For the frontend use the Node.js version in `frontend/.nvmrc`, then run `npm ci`
from `frontend/`. Follow its existing React/TypeScript/Vite patterns and scripts.

## Validation commands

Run backend checks from the repository root:

```powershell
python -m ruff check backend
python -m mypy
pytest backend/tests
pytest backend/tests --cov=backend --cov-report=term-missing
```

Run frontend checks from `frontend/`:

```powershell
npm test
npm run typecheck
npm run lint -- --max-warnings=0
npm run format:check
npm run build
```

For documentation-only changes, also run:

```powershell
git diff --check
```

Verify every newly introduced relative link and referenced local path. Run the
full backend/frontend suites when documentation changes a runtime contract,
configuration example, test command, or implementation claim.

## Git and delivery

- Work on the current task branch unless the user requests another branch.
- Stage only files belonging to the requested change.
- Use concise, intentional commit messages.
- Commit coherent verified outcomes regularly. When the user has authorized an
  ongoing publish workflow, push each such checkpoint to the current branch's
  configured remote; do not wait for a separate reminder after every task.
- Push only when requested or when continuing an explicitly authorized publish
  workflow.
- Report the branch, commit, validation results, and any remaining gaps.
- In a PR include the user/safety outcome, affected requirement and runtime IDs,
  configuration/migration impact, exact validation results and remaining gaps.
  Add screenshots when needed to review a visible UI change. Do not commit
  installation-owned `user_config.yml`, generated `app_cfg.yaml` or local evidence.
- Record unrelated baseline failures without rewriting unrelated files or
  reporting the check as passed. Discuss evidence respectfully and resolve
  safety concerns with a concrete decision.
