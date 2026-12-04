"""Run local verification batches and persist one reproducible evidence manifest."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import platform
import re
import shutil
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


REPO = Path(__file__).resolve().parents[1]
SKIP = {".git", ".beads", ".venv", "node_modules", "__pycache__",
        ".pytest_cache", ".mypy_cache", ".ruff_cache", ".test-dist"}


def digest(value: Any) -> str:
    """Hash structured inputs deterministically."""
    return hashlib.sha256(json.dumps(value, sort_keys=True).encode()).hexdigest()


def local_path(root: Path, name: str) -> Path:
    """Resolve a repository-relative input without following symlinks outside it."""
    if not isinstance(name, str) or Path(name).is_absolute():
        raise ValueError("Paths must be repository-relative strings.")
    path = root / name
    resolved = path.resolve()
    if not resolved.is_relative_to(root) or resolved != path.absolute():
        raise ValueError(f"Path escapes the repository or uses indirection: {name}")
    if not path.exists():
        raise ValueError(f"Missing input: {name}")
    return path


def input_digest(root: Path, names: list[str]) -> str:
    """Fingerprint file contents, names, additions and deletions in input trees."""
    if not names or not isinstance(names, list):
        raise ValueError("Each check needs a nonempty inputs list.")
    hashes: dict[str, str] = {}
    for name in names:
        path = local_path(root, name)
        paths = sorted(path.rglob("*")) if path.is_dir() else [path]
        for item in paths:
            relative = item.relative_to(root)
            if any(part in SKIP for part in relative.parts):
                continue
            if item.is_symlink():
                raise ValueError(f"Symlink in verification inputs: {relative}")
            if not item.is_file() or item.suffix == ".pyc":
                continue
            if item.name.startswith(".env") and item.name != ".env.example":
                raise ValueError("Private environment files cannot be verification inputs.")
            hashes[relative.as_posix()] = hashlib.sha256(item.read_bytes()).hexdigest()
    if not hashes:
        raise ValueError("Verification inputs contain no files.")
    return digest(hashes)


def redact(value: str) -> str:
    """Remove common credential assignments and secret environment values."""
    for key, secret in os.environ.items():
        if len(secret) >= 6 and re.search(r"token|secret|password|credential|private_key", key, re.I):
            value = value.replace(secret, "[REDACTED]")
    value = re.sub(r"(?i)(bearer\s+)[\w.\-/+=]+", r"\1[REDACTED]", value)
    return re.sub(
        r"(?i)((?:token|password|secret|api_key)\s*[=:]\s*)[^\s,;]+",
        r"\1[REDACTED]", value,
    )


def command_argv(command: Any) -> list[str]:
    """Resolve an argument vector without a shell or interpolated command text."""
    if not isinstance(command, list) or not command or any(
        not isinstance(arg, str) or not arg for arg in command
    ):
        raise ValueError("command must be a nonempty list of nonempty strings.")
    executable = sys.executable if command[0] == "python" else shutil.which(command[0])
    if not executable:
        raise ValueError(f"Executable not found: {command[0]}")
    return [executable, *command[1:]]


def run_batch(
    root: Path, plan: dict[str, Any], *, issue: str, environment: str,
    environment_fingerprint: str, reuse: bool = False, final: bool = False,
    previous: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """Execute checks; reuse only matching PASS observations in intermediate runs."""
    if not isinstance(plan, dict) or (previous is not None and not isinstance(previous, dict)):
        raise ValueError("Plan and previous evidence must be JSON objects.")
    if reuse and (final or not environment_fingerprint):
        raise ValueError("Reuse requires a known environment fingerprint and cannot be final.")
    checks = plan.get("checks")
    if not isinstance(checks, list) or not checks:
        raise ValueError("Plan must contain a nonempty checks list.")
    if any(not isinstance(check, dict) for check in checks):
        raise ValueError("Every check must be an object.")
    ids = [check.get("id") for check in checks]
    if any(not isinstance(key, str) or not key for key in ids) or len(set(ids)) != len(ids):
        raise ValueError("Check IDs must be unique nonempty strings.")
    revision = subprocess.check_output(
        ["git", "rev-parse", "HEAD"], cwd=root, text=True,
    ).strip()
    prior = {row["id"]: row for row in (previous or {}).get("checks", [])}
    results: list[dict[str, Any]] = []
    for check in checks:
        argv = command_argv(check.get("command"))
        cwd = local_path(root, check.get("cwd", "."))
        if not cwd.is_dir():
            raise ValueError("Check cwd must be a directory.")
        inputs = check.get("inputs", [])
        before = input_digest(root, inputs)
        timeout = check.get("timeout_seconds", 300)
        if not isinstance(timeout, (float, int)) or timeout <= 0:
            raise ValueError("timeout_seconds must be positive.")
        fingerprint = digest({
            "check": check, "inputs": before, "revision": revision,
            "environment": environment, "environment_fingerprint": environment_fingerprint,
            "process_environment": digest(dict(os.environ)),
            "platform": platform.platform(), "python": sys.version,
            "runner": hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
            "executable": hashlib.sha256(Path(argv[0]).read_bytes()).hexdigest(),
        })
        old = prior.get(check["id"], {})
        if reuse and old.get("verdict") == "PASS" and old.get("fingerprint") == fingerprint:
            results.append({**old, "reused": True})
            continue
        started = datetime.now(timezone.utc).isoformat()
        try:
            process = subprocess.run(
                argv, cwd=cwd, capture_output=True, text=True, encoding="utf-8",
                errors="replace", timeout=timeout, check=False,
            )
            code, output = process.returncode, process.stdout + process.stderr
        except subprocess.TimeoutExpired:
            code, output = -1, f"Timed out after {timeout} seconds."
        unchanged = input_digest(root, inputs) == before
        results.append({
            "id": check["id"], "fingerprint": fingerprint, "input_fingerprint": before,
            "revision": revision, "command": check["command"], "cwd": check.get("cwd", "."),
            "cases": check.get("cases", []), "requirements": check.get("requirements", []),
            "expected": check.get("expected", "Exit status 0; case interpretation required."),
            "started_at": started, "finished_at": datetime.now(timezone.utc).isoformat(),
            "exit_code": code, "inputs_unchanged": unchanged, "reused": False,
            "verdict": "PASS" if code == 0 and unchanged else "FAIL",
            "output": redact(output),
        })
    # A later check must not silently invalidate an earlier observation.
    for check, row in zip(checks, results, strict=True):
        if input_digest(root, check["inputs"]) != row["input_fingerprint"]:
            row.update(verdict="FAIL", inputs_unchanged=False)
    if subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=root, text=True).strip() != revision:
        raise ValueError("Candidate revision changed during verification.")
    return {
        "schema_version": 1, "issue": issue, "revision": revision,
        "approved_artifact_revision": plan.get("approved_artifact_revision", "not applicable"),
        "environment": environment, "environment_fingerprint": environment_fingerprint,
        "final": final, "recorded_at": datetime.now(timezone.utc).isoformat(),
        "verdict": "PASS" if all(row["verdict"] == "PASS" for row in results) else "FAIL",
        "checks": results,
    }


def main(argv: list[str] | None = None) -> int:
    """Write local evidence and print only compact check verdicts."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--plan", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--issue", required=True)
    parser.add_argument("--environment", required=True)
    parser.add_argument("--environment-fingerprint", default="")
    parser.add_argument("--reuse", action="store_true")
    parser.add_argument("--final", action="store_true")
    args = parser.parse_args(argv)
    output: Path | None = None
    try:
        destination: Path = args.output.resolve()
        evidence_root = (REPO / ".beads/evidence").resolve()
        if not destination.is_relative_to(evidence_root):
            raise ValueError("Output must be local under .beads/evidence/.")
        if destination == args.plan.resolve():
            raise ValueError("Evidence output cannot overwrite the plan.")
        output = destination
        previous = json.loads(output.read_text(encoding="utf-8")) if args.reuse and output.exists() else None
        result = run_batch(
            REPO, json.loads(args.plan.read_text(encoding="utf-8")),
            issue=args.issue, environment=args.environment,
            environment_fingerprint=args.environment_fingerprint,
            reuse=args.reuse, final=args.final, previous=previous,
        )
        output.parent.mkdir(parents=True, exist_ok=True)
        temporary = output.with_suffix(output.suffix + ".tmp")
        temporary.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        temporary.replace(output)
        print(json.dumps({"verdict": result["verdict"], "evidence": str(output), "checks": [
            {"id": row["id"], "verdict": row["verdict"], "reused": row["reused"]}
            for row in result["checks"]
        ]}))
        return 0 if result["verdict"] == "PASS" else 1
    except (OSError, ValueError, TypeError, KeyError, subprocess.SubprocessError) as exc:
        message = redact(str(exc))
        if output is not None:
            try:
                output.parent.mkdir(parents=True, exist_ok=True)
                output.write_text(json.dumps({
                    "schema_version": 1, "issue": args.issue, "verdict": "BLOCKED",
                    "recorded_at": datetime.now(timezone.utc).isoformat(),
                    "error": message, "checks": [],
                }, indent=2) + "\n", encoding="utf-8")
            except OSError:
                pass
        print(f"Evidence unavailable: {message}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
