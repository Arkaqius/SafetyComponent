---
name: "speckit-implement"
description: "Implement approved feature work from the verified Beads task graph."
compatibility: "Requires spec-kit project structure with .specify/ directory"
metadata:
  author: "github-spec-kit"
  source: "templates/commands/implement.md"
---

## Pre-Execution Checks

**Check for extension hooks (before implementation)**:
- Check if `.specify/extensions.yml` exists in the project root.
- If it exists, read it and look for entries under the `hooks.before_implement` key
- If the YAML cannot be parsed or is invalid, do not skip silently: tell the user that `.specify/extensions.yml` could not be read (include the parser error) and that no hooks were checked, including any mandatory (`optional: false`) hooks registered there, then continue normally
- Filter out hooks where `enabled` is explicitly `false`. Treat hooks without an `enabled` field as enabled by default.
- For each remaining hook, do **not** attempt to interpret or evaluate hook `condition` expressions:
  - If the hook has no `condition` field, or it is null/empty, treat the hook as executable
  - If the hook defines a non-empty `condition`, skip the hook and leave condition evaluation to the HookExecutor implementation
- When constructing command invocations from hook command names, replace dots (`.`) with hyphens (`-`). For example, `speckit.git.commit` → `$speckit-git-commit`.
- For each executable hook, output the following based on its `optional` flag:
  - **Optional hook** (`optional: true`):
    ```
    ## Extension Hooks

    **Optional Pre-Hook**: {extension}
    Command: `/{command}`
    Description: {description}

    Prompt: {prompt}
    To execute: `/{command}`
    ```
  - **Mandatory hook** (`optional: false`):
    ```
    ## Extension Hooks

    **Automatic Pre-Hook**: {extension}
    Executing: `/{command}`
    EXECUTE_COMMAND: {command}

    Wait for the result of the hook command before proceeding to the Outline.
    ```
    After emitting the block above you MUST actually invoke the hook and wait for it to finish before continuing. Run it the same way you would run the command yourself in this agent/session (the invocation may differ from the literal `{command}` id shown above, e.g. a skills-mode agent runs it as `/skill:speckit-...` or `$speckit-...`). Emitting the block alone does not run the hook.
- If no hooks are registered or `.specify/extensions.yml` does not exist, skip silently

## Implementation

Use the single lean workflow in [AGENTS.md](../../../AGENTS.md#lean-workflow). The primary agent may implement directly; delegate only useful specialist work and independent product acceptance. Keep state and concise handoffs in Beads, without Agent Mail. Work on coherent outcomes and batch related acceptance cases against one candidate, preserving per-task prerequisites and per-case verdicts. Use one tester's pre-implementation baseline and later acceptance of another author's product code; an extra review of test authorship is not a default gate. Use the [shared evidence runner](../../../docs/WORKFLOW_EVIDENCE.md) for local automated checks. Required completion and release checks always run afresh. A workflow change never resumes user-paused product work.

If the workflow passes `SPECIFY_FEATURE_DIRECTORY=<path>`, set that environment variable for the resolver command and verify its returned path matches the explicit input.

1. Resolve the active feature with `python .specify/scripts/python/check_prerequisites.py --json`. Use its absolute `FEATURE_DIR`. Run `python tools/strictdoc_workflow.py architecture "<FEATURE_DIR>" --verification-plan` and `python tools/register_speckit_tasks.py "<FEATURE_DIR>" --check`. Stop on failure.
2. Read approved requirements, ADRs, plan, referenced contracts and runbooks. Inspect the feature's requirements-quality checklists as read-only review evidence. If any checklist is incomplete, report it and obtain the user's decision before proceeding, as specified by the existing checklist gate.
3. Select work from `bd ready` intersected with the verified feature graph. Read each task with `bd show`. Have the assigned role atomically claim it using `bd update <id> --claim`. Respect blockers, phase ordering and one writer per file. Run independent work concurrently when files and prerequisites permit.
4. Implement through normal entry points and verify the task's acceptance evidence before closing it. For safety contracts, derive verification from the contract before inspecting the solution. Assign independent software verification (static analysis, lint, unit, integration and qualification) to `target_integration_tester`. Assign all system tests on production or other real deployment environments, including degradation and recovery, to `end_user_validator`. Follow repository permission rules for target tests and deployment.
5. Record checks and evidence in Beads and hand off by its issue ID. Close only verified work. If a failure blocks dependencies, keep the issue open, record the blocker and continue independent work. Recheck the graph at completion and report unresolved work and validation.

## Mandatory Post-Execution Hooks

**You MUST complete this section before reporting completion to the user.**

Check if `.specify/extensions.yml` exists in the project root.
- If it does not exist, or no hooks are registered under `hooks.after_implement`, skip to the Completion Report.
- If it exists, read it and look for entries under the `hooks.after_implement` key.
- If the YAML cannot be parsed or is invalid, do not skip silently: tell the user that `.specify/extensions.yml` could not be read (include the parser error) and that no hooks were checked, including any mandatory (`optional: false`) hooks registered there, then continue to the Completion Report.
- Filter out hooks where `enabled` is explicitly `false`. Treat hooks without an `enabled` field as enabled by default.
- For each remaining hook, do **not** attempt to interpret or evaluate hook `condition` expressions:
  - If the hook has no `condition` field, or it is null/empty, treat the hook as executable
  - If the hook defines a non-empty `condition`, skip the hook and leave condition evaluation to the HookExecutor implementation
- When constructing command invocations from hook command names, replace dots (`.`) with hyphens (`-`). For example, `speckit.git.commit` → `$speckit-git-commit`.
- For each executable hook, output the following based on its `optional` flag:
  - **Mandatory hook** (`optional: false`) — **You MUST emit `EXECUTE_COMMAND:` for each mandatory hook**:
    ```
    ## Extension Hooks

    **Automatic Hook**: {extension}
    Executing: `/{command}`
    EXECUTE_COMMAND: {command}
    ```
    After emitting the block above you MUST actually invoke the hook and wait for it to finish before continuing. Run it the same way you would run the command yourself in this agent/session (the invocation may differ from the literal `{command}` id shown above, e.g. a skills-mode agent runs it as `/skill:speckit-...` or `$speckit-...`). Emitting the block alone does not run the hook.
  - **Optional hook** (`optional: true`):
    ```
    ## Extension Hooks

    **Optional Hook**: {extension}
    Command: `/{command}`
    Description: {description}

    Prompt: {prompt}
    To execute: `/{command}`
    ```

## Completion Report

Report final status with summary of completed work.

## Done When

- [ ] All in-scope tasks are verified and closed in Beads
- [ ] Implementation validated against specification, plan, and test coverage
- [ ] Extension hooks dispatched or skipped according to the rules in Mandatory Post-Execution Hooks above
- [ ] Completion reported to user with summary of completed work
