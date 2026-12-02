"""Regress sc-o7dw entrypoints without household imports or running services."""

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest


@pytest.fixture
def backend_copy(tmp_path: Path) -> Path:
    """Copy only tooling and lazy fixtures into an independent repository shape."""
    source = Path(__file__).resolve().parents[1] / "orchestrator" / "backend"
    backend = tmp_path / "orchestrator" / "backend"
    backend.mkdir(parents=True)
    shutil.copy2(source / "pyproject.toml", backend / "pyproject.toml")
    shutil.copytree(source / "tests" / "fixtures", backend / "tests" / "fixtures",
                    ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy2(source / "tests" / "conftest.py", backend / "tests" / "conftest.py")
    for relative in (
        "src/workflow_platform/__init__.py",
        "src/workflow_platform/nested/example.py",
        "migrations/example.py",
    ):
        path = backend / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text('"""Synthetic scope sentinel."""\n', encoding="utf-8")
    household = tmp_path / "backend"
    household.mkdir()
    (household / "__init__.py").write_text(
        'raise AssertionError("household backend imported")\n', encoding="utf-8"
    )
    (household / "test_household.py").write_text(
        'raise AssertionError("household test imported")\n', encoding="utf-8"
    )
    (backend / "tests" / "test_entrypoint_probe.py").write_text(
        '"""Collection probe independent of unfinished product tests."""\n'
        "import sys\n"
        "assert 'backend' not in sys.modules, 'household imported'\n"
        "assert 'orchestrator' not in sys.modules, 'root namespace imported'\n"
        "def test_probe(controlled_clock, fault_hooks):\n"
        "    assert controlled_clock.monotonic() == 0\n"
        "    assert not fault_hooks.hits\n",
        encoding="utf-8",
    )
    return backend


def run_python(cwd: Path, *arguments: str) -> subprocess.CompletedProcess[str]:
    """Run the selected test interpreter without inherited Python path aliases."""
    environment = os.environ.copy()
    for name in ("PYTHONPATH", "PYTEST_ADDOPTS", "PYTEST_PLUGINS"):
        environment.pop(name, None)
    environment["PYTHONDONTWRITEBYTECODE"] = "1"
    return subprocess.run(
        [sys.executable, *arguments], cwd=cwd, env=environment,
        text=True, capture_output=True, timeout=60, check=False,
    )


@pytest.mark.parametrize("entrypoint", ["root", "backend"])
def test_mypy_scope_is_backend_complete(backend_copy: Path, entrypoint: str) -> None:
    """sc-o7dw-MYPY-SCOPE selects every backend source, once, from either cwd."""
    root = backend_copy.parents[1]
    cwd = root if entrypoint == "root" else backend_copy
    config = os.path.relpath(backend_copy / "pyproject.toml", cwd)
    result = run_python(
        cwd, "-c",
        "import json, sys; from pathlib import Path; "
        "from mypy.main import process_options; "
        "sources, _ = process_options(['--config-file', sys.argv[1]]); "
        "print(json.dumps([(str(Path(s.path).resolve()), s.module) "
        "for s in sources]))",
        config,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    sources = json.loads(result.stdout)
    actual = [Path(path) for path, _ in sources]
    expected = set(backend_copy.rglob("*.py"))
    assert set(actual) == expected, (
        f"missing={expected - set(actual)}; outside={set(actual) - expected}"
    )
    assert len(actual) == len(set(actual)), "one source has multiple module names"
    modules = [module for _, module in sources]
    assert len(modules) == len(set(modules)), "module names collide"


@pytest.mark.parametrize("entrypoint", ["root", "backend"])
def test_pytest_collects_without_root_namespace(
    backend_copy: Path, entrypoint: str,
) -> None:
    """sc-o7dw-PYTEST-IMPORT collects one real probe with backend-local helpers."""
    root = backend_copy.parents[1]
    cwd = root if entrypoint == "root" else backend_copy
    tests = os.path.relpath(backend_copy / "tests", cwd)
    result = run_python(cwd, "-m", "pytest", tests, "--collect-only", "-q",
                        "-p", "no:cacheprovider")
    assert result.returncode == 0, result.stdout + result.stderr
    assert "1 test collected" in result.stdout, result.stdout
    assert "test_entrypoint_probe.py::test_probe" in result.stdout, result.stdout
    assert "skipped" not in result.stdout.lower(), result.stdout
    assert "xfail" not in result.stdout.lower(), result.stdout
