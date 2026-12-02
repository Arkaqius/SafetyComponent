"""Verify feature resolution independently of task files and Beads state."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest


SCRIPT = (
    Path(__file__).resolve().parents[1]
    / ".specify/scripts/python/check_prerequisites.py"
)
# Execute the real entry point, but fail before any external process can run.
# This protects even a developer machine with a working bd on PATH.
AUDITED_ENTRY = """
import runpy
import sys

def forbid_subprocess(event, args):
    if event in {"subprocess.Popen", "os.system", "os.posix_spawn", "os.spawn"}:
        raise RuntimeError("Resolver must not launch external processes")

sys.addaudithook(forbid_subprocess)
script = sys.argv.pop(1)
sys.argv[0] = script
sys.path.insert(0, str(__import__("pathlib").Path(script).parent))
runpy.run_path(script, run_name="__main__")
"""


@pytest.fixture
def project(tmp_path: Path) -> Path:
    """Create an isolated project with canonical artifacts and stale task data."""
    (tmp_path / ".specify").mkdir()
    feature = tmp_path / "docs/features/901-fixture"
    feature.mkdir(parents=True)
    for name in ("spec.md", "plan.md", "research.md", "quickstart.md", "tasks.md"):
        (feature / name).write_text(f"Fixture {name}\n", encoding="utf-8")
    (feature / "contracts").mkdir()
    (feature / "contracts/interface.md").write_text("Fixture contract", encoding="utf-8")
    (tmp_path / ".specify/feature.json").write_text(
        json.dumps({"feature_directory": "docs/features/901-fixture"}), encoding="utf-8"
    )
    return tmp_path


def invoke(
    project: Path, *args: str, feature: str | None = None, script: Path = SCRIPT
) -> subprocess.CompletedProcess[str]:
    """Run the resolver without inheriting the caller's active feature or tools."""
    env = {
        key: value for key, value in os.environ.items()
        if not key.startswith(("SPECIFY_", "SPECKIT_"))
    }
    env["SPECIFY_INIT_DIR"] = str(project)
    if feature is not None:
        env["SPECIFY_FEATURE_DIRECTORY"] = feature
    return subprocess.run(
        [sys.executable, "-c", AUDITED_ENTRY, str(script), *args],
        cwd=project,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=20,
        check=False,
    )


@pytest.mark.parametrize("has_legacy_tasks", [True, False])
def test_default_json_lists_only_present_canonical_documents(
    project: Path, has_legacy_tasks: bool
) -> None:
    feature = project / "docs/features/901-fixture"
    if not has_legacy_tasks:
        (feature / "tasks.md").unlink()
    result = invoke(project, "--json")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout) == {
        "FEATURE_DIR": str(feature),
        "AVAILABLE_DOCS": ["research.md", "contracts/", "quickstart.md"],
    }
    assert "tasks.md" not in result.stdout


@pytest.mark.parametrize("json_mode", [True, False])
def test_paths_only_keeps_canonical_paths_without_tasks(project: Path, json_mode: bool) -> None:
    args = ["--paths-only", "--json"] if json_mode else ["--paths-only"]
    result = invoke(project, *args)
    assert result.returncode == 0, result.stderr
    feature = project / "docs/features/901-fixture"
    expected = {
        "REPO_ROOT": str(project),
        "BRANCH": "901-fixture",
        "FEATURE_DIR": str(feature),
        "FEATURE_SPEC": str(feature / "spec.md"),
        "IMPL_PLAN": str(feature / "plan.md"),
    }
    actual = json.loads(result.stdout) if json_mode else dict(
        line.split(": ", 1) for line in result.stdout.splitlines()
    )
    assert actual == expected
    assert "tasks.md" not in result.stdout


@pytest.mark.parametrize("flag", ["--require-tasks", "--include-tasks"])
def test_obsolete_task_flags_are_argparse_errors(project: Path, flag: str) -> None:
    result = invoke(project, "--json", flag)
    assert result.returncode == 2
    assert "unrecognized arguments:" in result.stderr
    assert flag in result.stderr
    assert not result.stdout


def test_explicit_feature_overrides_stored_selection_without_paths_only_write(project: Path) -> None:
    selected = project / "docs/features/902-selected"
    selected.mkdir()
    for name in ("spec.md", "plan.md"):
        (selected / name).write_text("Selected fixture", encoding="utf-8")
    state = project / ".specify/feature.json"
    before = state.read_bytes()
    result = invoke(project, "--json", "--paths-only", feature="docs/features/902-selected")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["FEATURE_DIR"] == str(selected)
    assert state.read_bytes() == before
    result = invoke(project, "--json", feature="docs/features/902-selected")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["FEATURE_DIR"] == str(selected)
    assert json.loads(state.read_text(encoding="utf-8")) == {
        "feature_directory": "docs/features/902-selected"
    }


@pytest.mark.parametrize("plan_content", [None, ""])
def test_default_still_requires_nonempty_plan(project: Path, plan_content: str | None) -> None:
    plan = project / "docs/features/901-fixture/plan.md"
    if plan_content is None:
        plan.unlink()
    else:
        plan.write_text(plan_content, encoding="utf-8")
    result = invoke(project, "--json")
    assert result.returncode != 0
    assert "plan.md" in result.stderr
    assert not result.stdout


def test_require_spec_still_rejects_missing_spec(project: Path) -> None:
    (project / "docs/features/901-fixture/spec.md").unlink()
    result = invoke(project, "--json", "--require-spec")
    assert result.returncode != 0
    assert "spec.md" in result.stderr


def test_text_output_omits_legacy_tasks(project: Path) -> None:
    result = invoke(project)
    assert result.returncode == 0, result.stderr
    assert "AVAILABLE_DOCS:" in result.stdout
    assert "tasks.md" not in result.stdout
    assert "TASKS" not in result.stdout


@pytest.mark.parametrize("override", [False, True])
def test_template_core_and_override_resolution(project: Path, override: bool) -> None:
    templates = project / ".specify/templates"
    templates.mkdir()
    (templates / "plan-template.md").write_text("Core template", encoding="utf-8")
    if override:
        (templates / "overrides").mkdir()
        (templates / "overrides/plan-template.md").write_text("Local override", encoding="utf-8")
    result = invoke(project, "--json", "--template", "plan-template")
    assert result.returncode == 0, result.stderr
    assert json.loads(result.stdout)["TEMPLATE_CONTENT"] == (
        "Local override" if override else "Core template"
    )


@pytest.mark.parametrize("tasks_helper", [False, True])
def test_preset_template_composes_with_core(project: Path, tasks_helper: bool) -> None:
    name = "tasks-template" if tasks_helper else "plan-template"
    templates = project / ".specify/templates"
    templates.mkdir()
    (templates / f"{name}.md").write_text("Core template", encoding="utf-8")
    preset = project / ".specify/presets/fixture"
    preset.mkdir(parents=True)
    (preset / "suffix.md").write_text("Preset suffix", encoding="utf-8")
    (preset / "preset.yml").write_text(
        "provides:\n  templates:\n    - type: template\n"
        f"      name: {name}\n      file: suffix.md\n      strategy: append\n",
        encoding="utf-8",
    )
    result = (
        invoke(project, "--json", script=SCRIPT.with_name("setup_tasks.py"))
        if tasks_helper else invoke(project, "--json", "--template", name)
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(result.stdout)
    key = "TASKS_TEMPLATE_CONTENT" if tasks_helper else "TEMPLATE_CONTENT"
    assert payload[key] == "Core template\n\nPreset suffix"
    assert "TASKS" not in payload
    assert "tasks.md" not in payload["AVAILABLE_DOCS"]
    if tasks_helper:
        assert Path(payload["TASKS_TEMPLATE"]).is_file()


def test_missing_template_fails_clearly(project: Path) -> None:
    result = invoke(project, "--json", "--template", "missing-template")
    assert result.returncode != 0
    assert "missing-template" in result.stderr
    assert not result.stdout
