# Local workflow evidence

Use `tools/workflow_evidence.py` for a batch of local automated checks. It runs
argument vectors without shell interpolation, records outputs and exit codes in
one local JSON manifest, and prints only a compact summary. It does not update
Beads, approve requirements, infer acceptance or authorize live actions.

## Define a batch

Create a local plan under `.beads/evidence/<issue>/plan.json`. Each check needs
a unique `id`, a `command` argument array and nonempty `inputs`. Paths are
relative to the repository; `cwd` defaults to its root. Name broad input trees,
including code, tests, configuration, approved artifacts, tool scripts and
dependency locks that can influence the result. Add case IDs and requirement
UIDs when applicable. Example for workflow tooling:
For requirement-based acceptance also supply the approved artifact revision in
the top-level `approved_artifact_revision` field; the runner records it without
granting or verifying approval.

```json
{
  "checks": [
    {
      "id": "workflow-tests",
      "command": ["python", "-m", "pytest", "tools", "-q"],
      "cwd": ".",
      "inputs": ["tools", ".specify", ".agents", ".codex/agents", "AGENTS.md", "backend/requirements-dev.txt", "backend/requirements.txt", "ruff.toml", "mypy.ini"],
      "cases": [],
      "requirements": [],
      "expected": "Applicable workflow regressions pass; inspect skips and case coverage.",
      "timeout_seconds": 300
    }
  ]
}
```

```powershell
python tools/workflow_evidence.py --plan .beads/evidence/<issue>/plan.json --output .beads/evidence/<issue>/evidence.json --issue <issue> --environment windows-local --final
```

`python` resolves to the runner's interpreter. Use its intended virtual
environment. Missing inputs or tools block the run; failed commands, timeouts
and changing inputs fail the batch. Checks continue after a command failure so
one run can collect all independent results. Only include checks safe to execute
together; the runner does not implement a dependency graph.

## Reuse intermediate observations

Execution is the default. `--final` identifies required completion or release
checks and cannot be combined with `--reuse`. For an intermediate rerun only,
`--reuse --environment-fingerprint <digest>` can reuse a previous successful
observation from the output manifest. The fingerprint must cover the actual
installed tool/dependency versions, relevant configuration and external local
fixtures. A lockfile alone does not establish the installed environment. Omit
reuse whenever that identity or input coverage is uncertain.

The runner additionally fingerprints input names and contents, the exact check
definition, HEAD, runner and executable contents, Python/platform, and an opaque
digest of process environment variables. Any mismatch reruns the check. Input
directories include new and untracked files, excluding generated caches,
`.git`, `.beads`, `.venv` and `node_modules`. Represent dependencies in these
excluded trees in the environment fingerprint. Symlinks and missing inputs
are rejected. Reruns on a new HEAD are deliberately conservative even when the
selected files are unchanged. Reused rows preserve their original timestamps.

The runner's PASS means command exit status zero with stable declared inputs.
The verifier must still inspect assertion results, skipped cases and coverage,
record per-case expected/observed results, and report author verification in the
default single-agent workflow. Independent acceptance requires an actual separate
review explicitly requested by the user. An author's manifest is author evidence.
Reuse never supplies new real-target
observations or replaces human approval. Run required final checks afresh.

## Store and hand off

The output must remain under `.beads/evidence/`; it contains the raw command
output with best-effort credential redaction. Never put secrets in command
arguments or plan text. The runner does not dump environment variables or
input contents. Inspect and redact evidence before sharing; automated filtering
cannot guarantee removal of every private value. Keep private artifacts local.
Do not overwrite source files with an evidence output path.

In Beads record the batch's candidate/revision, per-case conclusions, unresolved
failures, manifest path and next action. Link that conclusion in the final
report rather than copying full logs. If a batch needs separate verifiers,
each records its assessment on the same issue; do not overwrite peer findings.

For pilot measurements follow [AGENTS.md](../AGENTS.md#sharing-decisions-and-evidence).

## RTK output pilot

RTK is optional for exploratory output, not a dependency of application builds
or verification. This Windows installation uses the OSS RTK 1.3.0 binary from
the [upstream release](https://github.com/rtk-ai/rtk/releases/tag/v1.3.0), checked
against the release asset SHA-256. It is installed under
`%LOCALAPPDATA%/Programs/rtk/rtk.exe`; user PATH includes that directory for new
processes. In an existing PowerShell process, invoke it explicitly:

```powershell
$rtkExe = Join-Path $env:LOCALAPPDATA 'Programs/rtk/rtk.exe'
& $rtkExe git status --short
& $rtkExe git log -5 --oneline
& $rtkExe gain --project
```

Prefer compact native commands too: `rg -n` with a scoped path, `git diff --stat`,
and `bd ... --json` projected to the needed fields. Do not dump whole files or
dependency histories into the chat. The evidence runner already prints compact
summaries while keeping full command output locally; keep its required checks
unfiltered. Use RTK only where the command's semantics and exit status have been
checked, and use the original command to resolve an incomplete result.

The upstream Codex init preview installs a `Bash` hook. This Windows workflow
uses PowerShell through `functions.exec`, so automatic interception is not
assumed and that hook is not installed. Use explicit RTK commands instead. No
API proxy, additional model, or global Codex configuration is needed. The pilot
records raw/filtered output lengths and exit codes under `.beads/evidence/`;
output-byte reductions are not measured billing or total-token savings.

To roll back, remove the RTK directory from user PATH and stop prefixing commands
with RTK. No verification scripts need to change. Restore project Codex defaults
through Git if needed; retain any installation-owned overrides separately.
