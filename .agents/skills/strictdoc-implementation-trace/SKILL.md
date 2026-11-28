---
name: strictdoc-implementation-trace
description: Link SafetyComponent backend or frontend implementation to approved StrictDoc software requirement UIDs. Use when adding, reviewing, or repairing source-code traceability for an assigned SW requirement.
---

# Link implementation to StrictDoc software requirements

Read [AGENTS.md](../../../AGENTS.md), [CONTRIBUTING.md](../../../CONTRIBUTING.md), the assigned work item, and the approved feature requirements and plan. Confirm each input UID resolves to a `LAYER: SW` node. Follow its SYS allocation and any referenced ADR to identify the runtime behavior and its owning symbol. Send missing, ambiguous, or conflicting allocations to the requirement owner with the UID and revision. Route any change to approved artifacts through their review gate.

## Mark the code that implements the obligation

Use a backward `@relation` marker with `role=Implementation`. Put it on the smallest stable scope in the runtime path that owns the behavior. Add a separate marker for each fully or partly implemented requirement, and explain partial implementation in the handoff. Update or move the markers with the behavior when refactoring.

For Python, put `scope=function` in the function or method docstring, `scope=class` in a class docstring, or `scope=file` in the module docstring where the entire module is the appropriate scope. Replace the example UID with the approved one.

```python
def classify_sample(age_seconds: float, limit_seconds: float) -> str:
    """Classify an otherwise valid sample at the configured age limit.

    @relation(F023-SW-001, scope=function, role=Implementation)
    """
    return "STALE" if age_seconds >= limit_seconds else "FRESH"
```

In TypeScript and TSX, use paired generic range markers with the same UID and role. Place the comments in valid source syntax outside JSX markup when possible. StrictDoc 0.32.1 uses its generic parser for these files, and role-bearing line markers require a matching File role in the grammar.

```typescript
// @relation(F023-SW-001, scope=range_start, role=Implementation)
export function classifySample(ageSeconds: number, limitSeconds: number): string {
  return ageSeconds >= limitSeconds ? "STALE" : "FRESH";
}
// @relation(F023-SW-001, scope=range_end, role=Implementation)
```

Use source markers with the existing `Parent`/`Refines` requirement grammar. A forward `TYPE: File` link needs a grammar that admits it and a reviewed requirement update. For generated or external code, trace the owned source that actually controls the behavior. Report any remaining link gap if a stable source location is unavailable.

## Verify source traceability

Use the version pinned in [requirements-strictdoc.txt](../../../tools/requirements-strictdoc.txt). If the project has a source-trace configuration for the feature, reuse it. Otherwise create a temporary `strictdoc_config.py` outside the checkout with a small allowlist of the files under review. This example assumes the command runs from the repository root. Substitute actual source paths and include every requirement document referenced by the scanned files.

```python
from pathlib import Path

from strictdoc.core.project_config import ProjectConfig


def create_config() -> ProjectConfig:
    return ProjectConfig(
        project_features=["REQUIREMENT_TO_SOURCE_TRACEABILITY"],
        source_root_path=str(Path.cwd()),
        include_source_paths=["backend/sample.py", "frontend/src/sample.ts"],
    )
```

```powershell
strictdoc export "<feature>/requirements.sdoc" --config "<scratch>/strictdoc_config.py" --formats=html --output-dir "<scratch>/trace" --no-parallelization
```

Open the exported requirement and its source view. Check both directions for each changed UID, the `Implementation` role, and the linked file and scope. Check export diagnostics even when the command exits successfully. If a scanned file links to other features, include their requirement documents in the export. Fix mismatched UIDs, unbalanced ranges, excluded files, and unexpected scopes before counting a link as verified. The repository's requirements and architecture guard checks document structure and planned coverage. Re-run the affected implementation tests and report the runtime result alongside the trace check.

Hand off the approved requirement revision, each UID and implementing path/symbol, export and test results, and uncovered behavior. Record the handoff against the assigned Beads item when applicable.

[StrictDoc User Guide for 0.32.1](https://github.com/strictdoc-project/strictdoc/blob/0.32.1/docs/strictdoc_01_user_guide.sdoc)
