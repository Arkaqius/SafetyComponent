"""Installation settings contracts use synthetic environment maps and temp paths."""

import builtins
import importlib
import json
import os
from collections.abc import Callable
from pathlib import Path
from types import ModuleType
from typing import Any
from urllib.parse import urlsplit

import pytest


@pytest.fixture
def settings_module() -> ModuleType:
    """Delay product import until test execution; never hide missing code."""
    return importlib.import_module("workflow_platform.settings")


@pytest.fixture
def installation(tmp_path: Path) -> dict[str, str]:
    """Describe one wholly synthetic installation without reading ambient secrets."""
    return {
        "ORCHESTRATOR_DATABASE_URL": (
            "postgresql+psycopg://app_user:fixture-app-only@postgres:5432/app_db"
        ),
        "ORCHESTRATOR_PREFECT_DATABASE_URL": (
            "postgresql+asyncpg://prefect_user:fixture-prefect-only"
            "@postgres:5432/prefect_db"
        ),
        "ORCHESTRATOR_PREFECT_API_URL": "http://prefect:4200/api",
        "ORCHESTRATOR_S3_ENDPOINT_URL": "http://s3:8333",
        "ORCHESTRATOR_S3_BUCKET": "fixture-artifacts",
        "ORCHESTRATOR_S3_ACCESS_KEY_ID": "fixture-s3-access",
        "ORCHESTRATOR_S3_SECRET_ACCESS_KEY": "fixture-s3-secret",
        "ORCHESTRATOR_RUNTIME_ARGV": json.dumps(["fixture-agent", "--json"]),
        "ORCHESTRATOR_WORKSPACE_ROOT": str(tmp_path / "workspaces"),
        "ORCHESTRATOR_BEADS_WORKSPACE_ROOT": str(tmp_path / "beads"),
        "ORCHESTRATOR_SKILL_ROOT": str(tmp_path / "skills"),
        "ORCHESTRATOR_OPERATOR_USERNAME": "fixture-operator",
        "ORCHESTRATOR_OPERATOR_PASSWORD": "fixture-operator-secret",
        "ORCHESTRATOR_OPERATOR_ACTOR_ID": "00000000-0000-4000-8000-000000000100",
    }


def test_single_explicit_environment_routes_separate_stores(
    settings_module: ModuleType, installation: dict[str, str],
) -> None:
    """F005-SW-020/021: configured endpoints/identities survive parsing unchanged.

    @relation(F005-SW-020, scope=function, role=Test)
    @relation(F005-SW-021, scope=function, role=Test)
    """
    settings = settings_module.Settings.from_env(installation)
    assert str(settings.database_url) == installation["ORCHESTRATOR_DATABASE_URL"]
    assert str(settings.prefect_database_url) == (
        installation["ORCHESTRATOR_PREFECT_DATABASE_URL"]
    )
    app_db = urlsplit(str(settings.database_url))
    prefect_db = urlsplit(str(settings.prefect_database_url))
    assert app_db.path != prefect_db.path
    assert app_db.username != prefect_db.username
    assert str(settings.prefect_api_url).rstrip("/") == "http://prefect:4200/api"
    assert str(settings.s3_endpoint_url).rstrip("/") == "http://s3:8333"
    assert settings.s3_bucket == "fixture-artifacts"
    assert settings.s3_access_key_id.get_secret_value() == "fixture-s3-access"
    assert settings.s3_secret_access_key.get_secret_value() == "fixture-s3-secret"
    assert list(settings.runtime_argv) == ["fixture-agent", "--json"]
    assert settings.operator_username == "fixture-operator"
    assert settings.operator_password.get_secret_value() == "fixture-operator-secret"
    assert str(settings.operator_actor_id) == (
        installation["ORCHESTRATOR_OPERATOR_ACTOR_ID"]
    )
    assert Path(settings.workspace_root) == (
        Path(installation["ORCHESTRATOR_WORKSPACE_ROOT"])
    )
    assert Path(settings.beads_workspace_root) == (
        Path(installation["ORCHESTRATOR_BEADS_WORKSPACE_ROOT"])
    )
    assert Path(settings.skill_root) == Path(installation["ORCHESTRATOR_SKILL_ROOT"])


@pytest.mark.parametrize("missing", [
    "ORCHESTRATOR_DATABASE_URL", "ORCHESTRATOR_PREFECT_DATABASE_URL",
    "ORCHESTRATOR_PREFECT_API_URL", "ORCHESTRATOR_S3_ENDPOINT_URL",
    "ORCHESTRATOR_S3_BUCKET", "ORCHESTRATOR_S3_ACCESS_KEY_ID",
    "ORCHESTRATOR_S3_SECRET_ACCESS_KEY", "ORCHESTRATOR_RUNTIME_ARGV",
    "ORCHESTRATOR_WORKSPACE_ROOT", "ORCHESTRATOR_BEADS_WORKSPACE_ROOT",
    "ORCHESTRATOR_SKILL_ROOT", "ORCHESTRATOR_OPERATOR_USERNAME",
    "ORCHESTRATOR_OPERATOR_PASSWORD", "ORCHESTRATOR_OPERATOR_ACTOR_ID",
])
@pytest.mark.parametrize("replacement", [None, "", "   "])
def test_missing_or_blank_required_setting_is_explicitly_refused(
    settings_module: ModuleType, installation: dict[str, str],
    monkeypatch: pytest.MonkeyPatch, missing: str, replacement: str | None,
) -> None:
    """F005-SW-020/021/023: no runtime/store/identity fallback hides missing input.

    @relation(F005-SW-020, scope=function, role=Test)
    @relation(F005-SW-021, scope=function, role=Test)
    @relation(F005-SW-023, scope=function, role=Test)
    """
    # A complete fake ambient environment must not repair an incomplete explicit map.
    monkeypatch.setattr(os, "environ", dict(installation))
    incomplete = dict(installation)
    if replacement is None:
        del incomplete[missing]
    else:
        incomplete[missing] = replacement
    with pytest.raises(ValueError) as error:
        settings_module.Settings.from_env(incomplete)
    diagnostic = str(error.value).lower()
    assert missing.lower() in diagnostic or missing.removeprefix(
        "ORCHESTRATOR_"
    ).lower() in diagnostic
    for secret in ["fixture-app-only", "fixture-prefect-only", "fixture-s3-secret",
                   "fixture-operator-secret"]:
        assert secret not in str(error.value)


@pytest.mark.parametrize("name,value", [
    ("ORCHESTRATOR_DATABASE_URL", "sqlite:///:memory:"),
    ("ORCHESTRATOR_DATABASE_URL", "not-a-url"),
    ("ORCHESTRATOR_PREFECT_DATABASE_URL", "sqlite:///prefect.db"),
    ("ORCHESTRATOR_PREFECT_API_URL", "not-a-url"),
    ("ORCHESTRATOR_S3_ENDPOINT_URL", "not-a-url"),
    ("ORCHESTRATOR_S3_ENDPOINT_URL", "ftp://s3:8333"),
    ("ORCHESTRATOR_S3_BUCKET", "bucket/with/slashes"),
    ("ORCHESTRATOR_RUNTIME_ARGV", "fixture-agent --json"),
    ("ORCHESTRATOR_RUNTIME_ARGV", "[]"),
    ("ORCHESTRATOR_RUNTIME_ARGV", '["", "--json"]'),
    ("ORCHESTRATOR_RUNTIME_ARGV", '["fixture-agent", 42]'),
    ("ORCHESTRATOR_RUNTIME_ARGV", '{"command": "fixture-agent"}'),
    ("ORCHESTRATOR_RUNTIME_ARGV", '["fixture-agent", "bad\\u0000arg"]'),
    ("ORCHESTRATOR_OPERATOR_ACTOR_ID", "not-a-uuid"),
    ("ORCHESTRATOR_WORKSPACE_ROOT", "relative/workspace"),
    ("ORCHESTRATOR_BEADS_WORKSPACE_ROOT", "relative/beads"),
    ("ORCHESTRATOR_SKILL_ROOT", "relative/skills"),
])
def test_malformed_installation_setting_has_no_successful_fallback(
    settings_module: ModuleType, installation: dict[str, str], name: str, value: str,
) -> None:
    """F005-SW-020/021/023: malformed settings cannot become a usable installation.

    @relation(F005-SW-020, scope=function, role=Test)
    @relation(F005-SW-021, scope=function, role=Test)
    @relation(F005-SW-023, scope=function, role=Test)
    """
    installation[name] = value
    with pytest.raises(ValueError):
        settings_module.Settings.from_env(installation)


@pytest.mark.parametrize("shared", ["database", "user", "both"])
def test_application_and_prefect_database_ownership_is_separate(
    settings_module: ModuleType, installation: dict[str, str], shared: str,
) -> None:
    """F005-SW-020/023: one server is allowed; shared database/user is refused.

    @relation(F005-SW-020, scope=function, role=Test)
    @relation(F005-SW-023, scope=function, role=Test)
    """
    user = "app_user" if shared in {"user", "both"} else "prefect_user"
    database = "app_db" if shared in {"database", "both"} else "prefect_db"
    installation["ORCHESTRATOR_PREFECT_DATABASE_URL"] = (
        f"postgresql+asyncpg://{user}:fixture-only@postgres:5432/{database}"
    )
    with pytest.raises(ValueError):
        settings_module.Settings.from_env(installation)


@pytest.mark.parametrize("other", [
    "ORCHESTRATOR_BEADS_WORKSPACE_ROOT", "ORCHESTRATOR_SKILL_ROOT",
])
def test_writable_execution_workspace_does_not_alias_other_roots(
    settings_module: ModuleType, installation: dict[str, str], other: str,
) -> None:
    """F005-SW-023: runtime work and tool workspace/input roots stay separate.

    @relation(F005-SW-023, scope=function, role=Test)
    """
    installation[other] = installation["ORCHESTRATOR_WORKSPACE_ROOT"]
    with pytest.raises(ValueError):
        settings_module.Settings.from_env(installation)


def test_ambient_environment_and_implicit_dotenv_cannot_override_surface(
    settings_module: ModuleType, installation: dict[str, str],
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """F005-SW-021/023: use only the operator-supplied map, never a hidden source.

    @relation(F005-SW-021, scope=function, role=Test)
    @relation(F005-SW-023, scope=function, role=Test)
    """
    poison = {**installation, "ORCHESTRATOR_S3_BUCKET": "ambient-wrong-bucket",
              "HA_TOKEN": "fake-household-token", "HA_URL": "http://no-ha.invalid"}
    monkeypatch.setattr(os, "environ", poison)
    monkeypatch.chdir(tmp_path)
    dotenv = tmp_path / ".env"
    dotenv.write_text("ORCHESTRATOR_S3_BUCKET=dotenv-wrong-bucket\n", encoding="utf-8")
    before = dotenv.read_bytes()
    settings = settings_module.Settings.from_env(installation)
    assert settings.s3_bucket == "fixture-artifacts"
    assert list(settings.runtime_argv) == ["fixture-agent", "--json"]
    assert dotenv.read_bytes() == before
    assert "fake-household-token" not in repr(settings)


def test_household_imports_files_and_credentials_are_not_dependencies(
    installation: dict[str, str], monkeypatch: pytest.MonkeyPatch, tmp_path: Path,
) -> None:
    """F005-SW-023: standalone parsing uses no AppDaemon/HA module or config file.

    @relation(F005-SW-023, scope=function, role=Test)
    """
    original_import = builtins.__import__
    calls: list[str] = []

    def deny_household_import(name: str, *args: Any, **kwargs: Any) -> Any:
        if name.split(".")[0] in {"backend", "appdaemon", "homeassistant", "hassapi"}:
            calls.append(name)
            raise ImportError("Household imports are not available in this fixture")
        return original_import(name, *args, **kwargs)

    # Use a new module execution so a previous test's import cannot hide dependency.
    monkeypatch.setattr(builtins, "__import__", deny_household_import)
    monkeypatch.setattr(os, "environ", {})
    monkeypatch.chdir(tmp_path)
    module = importlib.import_module("workflow_platform.settings")
    module = importlib.reload(module)
    settings = module.Settings.from_env(installation)
    assert settings.s3_bucket == "fixture-artifacts"
    assert calls == []
    assert list(tmp_path.iterdir()) == []


def test_settings_repr_does_not_disclose_configured_secrets(
    settings_module: ModuleType, installation: dict[str, str],
) -> None:
    """F005-SW-021: configured synthetic secret values cannot escape via repr.

    @relation(F005-SW-021, scope=function, role=Test)
    """
    settings = settings_module.Settings.from_env(installation)
    for display in (repr(settings), str(settings)):
        for value in ["fixture-app-only", "fixture-prefect-only", "fixture-s3-access",
                      "fixture-s3-secret", "fixture-operator-secret"]:
            assert value not in display
    password: Callable[[], str] = settings.operator_password.get_secret_value
    assert password() == installation["ORCHESTRATOR_OPERATOR_PASSWORD"]
