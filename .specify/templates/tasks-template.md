---
description: "Structured Beads task graph template for feature implementation"
---

# Task graph: [FEATURE NAME]

**Input**: Approved feature artifacts under `docs/features/[feature]/`.
**Prerequisites**: `spec.md`, `plan.md`, `requirements.sdoc`,
`architecture.sdoc`, `verification.json` and referenced contracts/runbooks.

Beads owns task descriptions, owners, dependencies, progress and completion.
Generate one JSON object for the registrar's standard input. Do not generate a
Markdown task list or maintain a second copy of task status in this template.

## Required task fields

| Field | Rule |
| --- | --- |
| id | Stable sequential identifier, such as T001. Preserve IDs on retry. |
| phase | setup, foundation, story or polish. |
| story | US1, US2, etc. in a story phase; null otherwise. |
| description | Responsible roster role, scope, observable completion criterion and verification case IDs when applicable. |
| files | Nonempty list of exact repository-relative paths with one writer per file. |
| requirements | Applicable approved StrictDoc UIDs for implementation or verification work. |
| dependencies | All direct prerequisite task IDs; use an empty array only for genuine root work. |

Group work by story and phase, preserving cross-story and cross-phase
prerequisites. Parallel work must have disjoint write ownership, including
directory/file overlaps. State which interfaces and evidence each consumer
requires; shared files and unfinished contracts impose dependencies.

Size tasks by observable outcomes, not files or commands. One baseline task
and one independent acceptance task can cover a coherent contract or journey
across several implementation tasks. Preserve individual case verdicts. Do not
add a separate test-authorship review by default. Split when ownership,
dependencies, authorization or a useful checkpoint requires it. Follow the
[lean workflow](../../AGENTS.md#work-size-and-independent-acceptance).

## JSON shape

Replace these examples with feature-specific tasks, paths, requirement UIDs,
case IDs and roster owners. This is a shape example, not a complete feature
graph or executable verification evidence.

```json
{
  "tasks": [
    {
      "id": "T001",
      "phase": "setup",
      "story": null,
      "description": "backend_engineer: Prepare the isolated package and verification configuration. Complete when package import and declared tooling entry points work.",
      "files": ["backend/pyproject.toml"],
      "requirements": ["FXXX-SW-001"],
      "dependencies": []
    },
    {
      "id": "T002",
      "phase": "story",
      "story": "US1",
      "description": "target_integration_tester: Author the approved boundary regression for CASE-001. Complete when tests collect and reproduce the expected failing behavior before implementation; this is not a PASS verification claim.",
      "files": ["backend/tests/test_boundary.py"],
      "requirements": ["FXXX-SW-001"],
      "dependencies": ["T001"]
    },
    {
      "id": "T003",
      "phase": "story",
      "story": "US1",
      "description": "backend_engineer: Implement the boundary contract. Complete when CASE-001 passes with the approved observable result.",
      "files": ["backend/src/boundary.py"],
      "requirements": ["FXXX-SW-001"],
      "dependencies": ["T002"]
    },
    {
      "id": "T004",
      "phase": "polish",
      "story": null,
      "description": "target_integration_tester: Independently execute CASE-001 and applicable software checks for the exact candidate. Complete when required results PASS and reproducible evidence is recorded in Beads.",
      "files": ["evidence/software-verification.json"],
      "requirements": ["FXXX-SW-001"],
      "dependencies": ["T003"]
    }
  ]
}
```

## Verification and acceptance ordering

- Derive required checks from approved `verification.json` and repository rules.
  Safety-contract changes require automated regression coverage. Tests are not
  omitted merely because the feature description did not explicitly request them.
- Put contract and regression test authoring before dependent implementation.
  Distinguish a reproducible expected failure at authoring completion from the
  later verification task requiring PASS; do not make an early task depend on
  behavior that only a later implementation supplies.
- Assign software static analysis, lint, unit, integration and qualification
  checks to `target_integration_tester`. Include the applicable case IDs,
  expected results, candidate/configuration identity and evidence destination.
- Assign all real deployment system tests, including smoke, degradation,
  recovery/restoration, and operator validation to `end_user_validator`.
  Add explicit qualified-candidate, exact-target human authorization and
  preflight/restoration prerequisites before any live action.
- Keep actual human acceptance separate from software evidence and simulated
  operator exercises. Record restoration after the final operator scenarios too.
- Add final evidence consolidation and unresolved-finding review only after
  their direct prerequisites. No task graph grants deployment authorization.

## Registration and execution

Validate requirements, ADRs and verification coverage before preparing the
graph. Pass the JSON object through stdin to the registrar from the repository
root, substituting the resolved feature directory:

```text
python tools/register_speckit_tasks.py docs/features/<feature> --stdin
python tools/register_speckit_tasks.py docs/features/<feature> --check
```

Use a structured process call or literal shell here-string to supply stdin.
Stop on registration or check failure. Retry interrupted registration with the
same IDs and graph, rather than inventing replacement tasks. After successful
registration, use `bd ready`, `bd show <issue-id>` and the repository's Beads
procedure to claim work, record evidence and close verified tasks.
