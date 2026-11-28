---
name: strictdoc-authoring
description: Author or review SafetyComponent requirements, architectural decisions, and traceable documentation in StrictDoc. Use for requirements.sdoc, architecture.sdoc, related Spec Kit documents, and explicitly scoped StrictDoc Markdown work.
---

# Author requirements and documents with StrictDoc

Read [AGENTS.md](../../../AGENTS.md) and [CONTRIBUTING.md](../../../CONTRIBUTING.md). Apply the repository's brownfield documentation workflow. Identify the active feature, its review stage, the controlling HARA/SYS/SSRD documents, and the approved input revision. Use English for the source artifacts. Check claims about current behavior against code, tests, and the applicable system, example, and local installation configuration.

## Author the feature baseline

1. Start from the repository's [requirements template](../../../.specify/templates/overrides/strictdoc-requirements.sdoc). Keep the scope, assumptions, and scenarios in `spec.md`, with references to the normative UIDs in `requirements.sdoc`. Preserve published UIDs, and check new UIDs for conflicts across documents in the review scope. Adopt legacy Markdown requirements only as part of an explicit migration.
2. Set `LAYER` to `STAKEHOLDER`, `SYS`, or `SW` and `KIND` to `FUNCTIONAL`, `QUALITY`, or `CONSTRAINT`. Write a short `TITLE` and one independently verifiable obligation in `STATEMENT`. Name the responsible subject, trigger, operating conditions, and observable response. State units, comparison boundaries, timing origin, and degraded or recovery behavior where applicable. Use `VERIFICATION` to state how to observe the acceptance condition.
3. Trace from the child with `TYPE: Parent` and `ROLE: Refines`. A stakeholder requirement starts the hierarchy. A SYS requirement refines a stakeholder UID in the feature and/or cites current HARA goals in the comma-separated `SAFETY_GOALS` field. A SW requirement refines a SYS UID in the feature. Consult the [HARA](../../../docs/sys/SafetyConcept%20-%20HARA.sdoc) for actual goal IDs. In reviews, follow each allocation in both directions and check that it preserves the source obligation.
4. In planning, use the [architecture template](../../../.specify/templates/overrides/strictdoc-architecture.sdoc). Give each ADR a stable UID and populate `TITLE`, `CONTEXT`, `DECISION`, and `CONSEQUENCES`. Link it to the affected SYS or SW UIDs using `Parent` with `ROLE: Addresses` and cite the ADR UID in `plan.md`. Use one `NO_ADR` node with a reasoned `RATIONALE` if the plan requires no decision. Keep implementation status and verification results in the delivery evidence.

Example SW node inside the project's requirements grammar. `F023-SYS-001` represents an existing SYS node in the same feature.

```text
[REQUIREMENT]
UID: F023-SW-001
LAYER: SW
KIND: FUNCTIONAL
TITLE: Classify a sample at its age limit
STATEMENT: The sample classifier shall return STALE when sample age is greater than or equal to the configured age limit.
VERIFICATION: Supply an otherwise valid sample age just below, at, and above the limit and assert FRESH, STALE, and STALE respectively.
RELATIONS:
- TYPE: Parent
  VALUE: F023-SYS-001
  ROLE: Refines
```

## Write traceable documents

- Use `[DOCUMENT]` with `TITLE` in SDoc. Preserve the document's grammar, field order, and markup settings. Use `[[SECTION]]` and `[[/SECTION]]` for structure and `[TEXT]` for explanatory prose when the grammar supports it. Use `[LINK: UID]` in SDoc content for a navigation reference and `RELATIONS` for a traceability edge. Check that the linked nodes are included in the same export.
- When the task explicitly calls for StrictDoc's standalone Markdown format, use one H1, consecutive heading levels, and single blank lines between blocks outside protected content such as fenced code. Use fields such as `**UID**` and `**Statement**` under a requirement heading and check that the parser emits a requirement node. For a custom schema, use the document's `**Grammar**` reference to a `.gra.md` file and the appropriate `**Type**` on custom nodes. Consult the Markdown specification for field and relation syntax. The repository's feature gates read `requirements.sdoc` and `architecture.sdoc`.

```markdown
# Sample handling

## Expired sample indication

**UID**: MD-SAMPLE-001

**Statement**: The monitoring panel shall indicate expired samples.

## Classification at the exact boundary

**UID**: MD-SAMPLE-002 \
**Relations**:
- **Type**: Parent \
  **ID**: MD-SAMPLE-001

**Statement**: The sample classifier shall report STALE at the configured age limit.
```

## Validate and hand off

Use the version in [requirements-strictdoc.txt](../../../tools/requirements-strictdoc.txt). Set `<feature>` to the active feature directory and run the checks for the stage from the repository root.

```powershell
python tools/strictdoc_workflow.py requirements "<feature>"
python tools/strictdoc_workflow.py architecture "<feature>" --verification-plan
git diff --check
```

Run the architecture and verification check at plan review. For a standalone traceable document, export it with `strictdoc export "<document>" --formats=html,json --output-dir "<scratch-output>" --no-parallelization`. Include its relation targets as additional inputs. Inspect the JSON node types and UIDs and the rendered links. Review the statements, allocation and acceptance criteria after the parser checks. Verify changed local links, tables, examples, and commands. Report the requirement and ADR UIDs, reviewed revision, commands and outcomes, language parity, and any gap requiring a decision. Route changes to approved, revision-pinned artifacts through the relevant review gate.

[StrictDoc User Guide](https://github.com/strictdoc-project/strictdoc/blob/0.32.1/docs/strictdoc_01_user_guide.sdoc) · [StrictDoc Markdown Specification](https://github.com/strictdoc-project/strictdoc/blob/0.32.1/spec/Markdown.md)
