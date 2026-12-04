"""Check evidence reuse and failure boundaries without touching a deployment."""

import copy
import json
import sys
from pathlib import Path

import pytest

import workflow_evidence as evidence


@pytest.fixture
def batch(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> tuple[Path, dict]:
    """Provide isolated declared inputs and a deterministic candidate identity."""
    (tmp_path / "subject.txt").write_text("baseline", encoding="utf-8")
    monkeypatch.setattr(evidence.subprocess, "check_output", lambda *a, **k: "candidate\n")
    return tmp_path, {"checks": [{
        "id": "sample", "command": [sys.executable, "-c", "print('observed')"],
        "inputs": ["subject.txt"], "cases": ["CASE-1"], "requirements": ["SW-1"],
    }]}


def run(batch: tuple[Path, dict], **kwargs: object) -> dict:
    """Execute a batch in a known local environment."""
    root, plan = batch
    return evidence.run_batch(
        root, plan, issue="sample", environment="test", environment_fingerprint="env-v1",
        **kwargs,
    )


def test_reuse_preserves_original_observation(batch: tuple[Path, dict]) -> None:
    """Unchanged intermediate checks reuse PASS with its original timestamp."""
    first = run(batch)
    second = run(batch, reuse=True, previous=first)
    assert first["verdict"] == second["verdict"] == "PASS"
    assert second["checks"][0]["reused"] is True
    assert first["checks"][0]["started_at"] == second["checks"][0]["started_at"]
    assert second["checks"][0]["cases"] == ["CASE-1"]


@pytest.mark.parametrize("change", ["input", "addition", "deletion", "command", "environment", "revision"])
def test_changed_fingerprint_executes_again(
    batch: tuple[Path, dict], change: str, monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Relevant changes must never inherit an old PASS observation."""
    root, plan = batch
    plan["checks"][0]["inputs"] = ["inputs"]
    (root / "inputs").mkdir()
    (root / "inputs/a.txt").write_text("a", encoding="utf-8")
    (root / "inputs/b.txt").write_text("b", encoding="utf-8")
    first = run(batch)
    if change == "input":
        (root / "inputs/a.txt").write_text("changed", encoding="utf-8")
    elif change == "addition":
        (root / "inputs/c.txt").write_text("new", encoding="utf-8")
    elif change == "deletion":
        (root / "inputs/b.txt").unlink()
    elif change == "command":
        plan["checks"][0]["command"][-1] = "print('changed')"
    elif change == "environment":
        monkeypatch.setenv("WORKFLOW_TEST_INPUT", "changed")
    else:
        monkeypatch.setattr(evidence.subprocess, "check_output", lambda *a, **k: "new-head\n")
    result = run(batch, reuse=True, previous=first)
    assert result["checks"][0]["reused"] is False


def test_failed_checks_are_not_reused_and_do_not_stop_batch(batch: tuple[Path, dict]) -> None:
    """A failure remains visible while independent checks can still execute."""
    _, plan = batch
    passing = copy.deepcopy(plan["checks"][0])
    passing["id"] = "passing"
    plan["checks"][0]["command"][-1] = "raise SystemExit(4)"
    plan["checks"].append(passing)
    first = run(batch)
    result = run(batch, reuse=True, previous=first)
    assert result["verdict"] == "FAIL"
    assert result["checks"][0]["exit_code"] == 4
    assert result["checks"][0]["reused"] is False
    assert result["checks"][1]["verdict"] == "PASS"


def test_mutation_invalidates_even_an_earlier_check(batch: tuple[Path, dict]) -> None:
    """A later command changing declared inputs invalidates earlier evidence."""
    _, plan = batch
    mutating = copy.deepcopy(plan["checks"][0])
    mutating["id"] = "mutating"
    mutating["command"][-1] = "from pathlib import Path; Path('subject.txt').write_text('changed')"
    plan["checks"].append(mutating)
    result = run(batch)
    assert result["verdict"] == "FAIL"
    assert all(row["verdict"] == "FAIL" for row in result["checks"])


def test_final_checks_execute_and_reject_reuse(batch: tuple[Path, dict]) -> None:
    """Required final checks cannot silently become cached acceptance."""
    first = run(batch)
    assert run(batch, final=True, previous=first)["checks"][0]["reused"] is False
    with pytest.raises(ValueError, match="cannot be final"):
        run(batch, final=True, reuse=True, previous=first)
    with pytest.raises(ValueError, match="known environment"):
        evidence.run_batch(batch[0], batch[1], issue="x", environment="test",
                           environment_fingerprint="", reuse=True)


def test_missing_inputs_and_escaping_paths_block(batch: tuple[Path, dict]) -> None:
    """An incomplete or out-of-scope fingerprint is never positive evidence."""
    root, plan = batch
    for path in ["missing.txt", "../outside.txt"]:
        plan["checks"][0]["inputs"] = [path]
        with pytest.raises(ValueError):
            run(batch)
    with pytest.raises(ValueError):
        evidence.local_path(root, str(root))


def test_timeout_and_redaction(batch: tuple[Path, dict], monkeypatch: pytest.MonkeyPatch) -> None:
    """Timeouts fail and common credential outputs are not persisted verbatim."""
    monkeypatch.setenv("EXAMPLE_TOKEN", "sensitive-example")
    _, plan = batch
    plan["checks"][0]["command"][-1] = "print('sensitive-example password=hidden Bearer abcdef')"
    output = run(batch)["checks"][0]["output"]
    assert "sensitive-example" not in output and "hidden" not in output and "abcdef" not in output
    plan["checks"][0]["command"][-1] = "import time; time.sleep(2)"
    plan["checks"][0]["timeout_seconds"] = 0.05
    assert run(batch)["checks"][0]["verdict"] == "FAIL"


def test_cli_writes_local_manifest_and_compact_summary(
    batch: tuple[Path, dict], monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str],
) -> None:
    """The supported CLI writes one artifact and returns failure for bad plans."""
    root, plan = batch
    monkeypatch.setattr(evidence, "REPO", root)
    plan_path = root / "plan.json"
    plan_path.write_text(json.dumps(plan), encoding="utf-8")
    output = root / ".beads/evidence/test/evidence.json"
    argv = ["--plan", str(plan_path), "--output", str(output), "--issue", "x",
            "--environment", "test", "--final"]
    assert evidence.main(argv) == 0
    assert json.loads(output.read_text(encoding="utf-8"))["verdict"] == "PASS"
    assert "observed" not in capsys.readouterr().out
    plan_path.write_text('{"checks": []}', encoding="utf-8")
    assert evidence.main(argv) == 1
    assert json.loads(output.read_text(encoding="utf-8"))["verdict"] == "BLOCKED"
