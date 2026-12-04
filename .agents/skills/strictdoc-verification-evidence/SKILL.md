---
name: strictdoc-verification-evidence
description: Trace SafetyComponent verification cases and executable tests to approved StrictDoc requirement UIDs, then record reproducible execution evidence for the exact revision and environment. Use for static, automated, system, or stakeholder verification.
---

# Trace verification cases and execution evidence

Read [AGENTS.md](../../../AGENTS.md), the assigned work item, the approved requirements and interfaces, and each applicable case in `verification.json`. For independent verification, record the expected observable result and a counterexample before inspecting the implementation. Derive them from the requirement and its operating conditions. For target or operator work, follow the [release workflow](../../../docs/RELEASE_WORKFLOW.md) and use only the authorized candidate, target, actions and time window.

## Map the case ID to the requirement UID

During planning, put each stable case ID in `verification.json` with `requirements`, `method`, and `expected`. Provide the case steps, data, prerequisites, observable checkpoints, and the executable test selector or manual procedure in `quickstart.md`. Use the same case ID when reporting execution. A case can reference several requirements when its observations support each claimed condition. If the test covers part of a requirement, identify the covered condition and the remaining cases.

| Requirement layer | Methods that satisfy the planning check |
| --- | --- |
| `STAKEHOLDER` | `stakeholder` |
| `SYS` | `system` |
| `SW` | `static`, `unit`, `integration` |

```json
{
  "cases": [
    {
      "id": "TC-SAMPLE-001",
      "requirements": ["F023-SW-001"],
      "method": "unit",
      "expected": "An otherwise valid sample is FRESH just below the limit and STALE at or above it."
    }
  ]
}
```

Build fixtures and assertions for the observable contract, including applicable boundaries, failures and recovery. For pytest, put `role=Test` in the test function's docstring with `scope=function` and identify the case ID alongside the marker. For TypeScript or TSX, use paired `range_start` and `range_end` markers with the same UID and `role=Test` around the relevant test. For a manual or static case without a suitable source marker, cite its case ID and reproducible procedure or command in the approved plan and evidence. Route new cases or changes to approved plan artifacts through plan review.

```python
from sample import classify_sample


def test_classify_sample_at_limit() -> None:
    """TC-SAMPLE-001 checks classification below, at, and above the limit.

    @relation(F023-SW-001, scope=function, role=Test)
    """
    assert classify_sample(age_seconds=59.9, limit_seconds=60.0) == "FRESH"
    assert classify_sample(age_seconds=60.0, limit_seconds=60.0) == "STALE"
    assert classify_sample(age_seconds=60.1, limit_seconds=60.0) == "STALE"
```

## Verify links and record the run

Batch related cases against one candidate and use the [shared local evidence runner](../../../docs/WORKFLOW_EVIDENCE.md) instead of ad hoc evidence scripts. Record each case's expected and observed result; a successful command alone does not prove all case assertions. Keep one manifest reference in Beads. Reused observations cannot replace independent acceptance, required final checks or real-target evidence.

1. Run `python tools/strictdoc_workflow.py architecture "<feature>" --verification-plan` from the repository root. For executable test markers, use the [implementation trace export procedure](../strictdoc-implementation-trace/SKILL.md#verify-source-traceability) with the test files included in `include_source_paths`. Inspect the exported `Test` role, requirement UID, and test scope. Cross-check the case ID and selector against the approved plan and invocation.
2. Run the selected test, static check, or authorized procedure in the project's test environment. For the example, put `backend/` on `PYTHONPATH` and run `python -m pytest backend/tests/test_sample.py::test_classify_sample_at_limit --junitxml="<scratch>/TC-SAMPLE-001.xml"`. Record the exit status and inspect the case result in the output. For frontend tests, record the applicable runner, test file and case name. For manual checks, record the observed state or measurements and attach redacted logs or captures. Record skipped, blocked, and failed cases explicitly. The StrictDoc link identifies what the test exercises, and the executed result supplies evidence for that revision and environment.
3. Record the case ID, requirement UIDs, approved artifact revision, tested commit or candidate digest, run timestamp, command/selector or procedure, test environment and relevant inputs, expected and observed result, verdict, and durable artifact reference. For target runs, include the target alias, configuration fingerprint, and restoration outcome when applicable. Attach evidence to the assigned work item or authorized report and describe unresolved coverage. Keep runtime results outside the approval-pinned `verification.json` and `quickstart.md`.

[StrictDoc User Guide for 0.32.1](https://github.com/strictdoc-project/strictdoc/blob/0.32.1/docs/strictdoc_01_user_guide.sdoc)
