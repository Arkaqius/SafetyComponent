"""Validate the single installation environment before constructing services.

Parsing does not contact services, create directories, load dotenv files, or prove
readiness. Installation code supplies the environment explicitly; adapters must
still establish the health and readiness of their configured dependencies.
"""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import SplitResult, parse_qsl, unquote, urlsplit
from uuid import UUID

from pydantic import SecretStr


def _required(environment: Mapping[str, str], field: str) -> str:
    name = f"ORCHESTRATOR_{field.upper()}"
    value = environment.get(name)
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError(f"{name} must be a nonblank string without NUL")
    return value


def _url(value: str, field: str, schemes: set[str]) -> SplitResult:
    """Parse an endpoint without including credentials in diagnostics."""
    try:
        parsed = urlsplit(value)
        valid = (
            parsed.scheme in schemes
            and bool(parsed.hostname)
            and not parsed.fragment
            and not any(character.isspace() for character in value)
            and (parsed.port is None or parsed.port > 0)
        )
    except ValueError:
        valid = False
    if not valid:
        raise ValueError(f"ORCHESTRATOR_{field.upper()} has an invalid URL")
    return parsed


def _database(value: str, field: str) -> tuple[str, str]:
    parsed = _url(
        value, field, {"postgresql", "postgresql+psycopg", "postgresql+asyncpg"}
    )
    user = unquote(parsed.username or "")
    password = unquote(parsed.password or "")
    database = unquote(parsed.path.removeprefix("/"))
    # libpq connection parameters must not override validated ownership/routing.
    overrides = {"user", "password", "dbname", "database", "host", "port", "service"}
    if (
        not user.strip()
        or not password.strip()
        or not database.strip()
        or "/" in database
        or any("\0" in part for part in (user, password, database))
        or any(key.lower() in overrides for key, _ in parse_qsl(parsed.query))
    ):
        raise ValueError(
            f"ORCHESTRATOR_{field.upper()} requires explicit PostgreSQL "
            "credentials and one database without routing overrides"
        )
    return user, database


def _root(value: str, field: str) -> Path:
    path = Path(value)
    if not path.is_absolute():
        raise ValueError(f"ORCHESTRATOR_{field.upper()} must be an absolute path")
    try:
        return path.resolve(strict=False)
    except (OSError, RuntimeError, ValueError):
        raise ValueError(f"ORCHESTRATOR_{field.upper()} cannot be resolved") from None


@dataclass(frozen=True, slots=True, repr=False)
class DatabaseURL:
    """Hold a validated DSN with redacted display and explicit adapter access.

    ``str(url)`` deliberately reveals the DSN for database client construction.
    Log the settings object or ``repr(url)`` instead of converting a DSN to text.
    """

    _value: SecretStr

    def __str__(self) -> str:
        """Return the configured connection string for the database adapter."""
        return self._value.get_secret_value()

    def __repr__(self) -> str:
        """Return a diagnostic representation without connection credentials."""
        return "DatabaseURL('[REDACTED]')"


@dataclass(frozen=True, slots=True, repr=False)
class Settings:
    """Hold a validated, immutable installation profile for platform services.

    @relation(F005-SW-020, scope=class, role=Implementation)
    @relation(F005-SW-021, scope=class, role=Implementation)
    @relation(F005-SW-023, scope=class, role=Implementation)
    """

    database_url: DatabaseURL
    prefect_database_url: DatabaseURL
    prefect_api_url: str
    s3_endpoint_url: str
    s3_bucket: str
    s3_access_key_id: SecretStr
    s3_secret_access_key: SecretStr
    runtime_argv: tuple[str, ...]
    workspace_root: Path
    beads_workspace_root: Path
    skill_root: Path
    operator_username: str
    operator_password: SecretStr
    operator_actor_id: UUID

    @classmethod
    def from_env(cls, environment: Mapping[str, str]) -> Settings:
        """Validate the supplied mapping without implicit configuration loading.

        Executable/argument profiles are trusted installation configuration, not
        operator UI input. Their strings remain separate arguments; callers must
        invoke them without shell interpolation. Credentials are secret handles
        for owning services and must not enter runtime inputs or provenance.
        """
        fields = (
            "database_url", "prefect_database_url", "prefect_api_url",
            "s3_endpoint_url", "s3_bucket", "s3_access_key_id",
            "s3_secret_access_key", "runtime_argv", "workspace_root",
            "beads_workspace_root", "skill_root", "operator_username",
            "operator_password", "operator_actor_id",
        )
        values = {field: _required(environment, field) for field in fields}
        app_user, app_database = _database(values["database_url"], "database_url")
        prefect_user, prefect_database = _database(
            values["prefect_database_url"], "prefect_database_url"
        )
        if app_user == prefect_user or app_database == prefect_database:
            raise ValueError(
                "ORCHESTRATOR_DATABASE_URL and ORCHESTRATOR_PREFECT_DATABASE_URL "
                "must use separate PostgreSQL databases and users"
            )
        for field in ("prefect_api_url", "s3_endpoint_url"):
            endpoint = _url(values[field], field, {"http", "https"})
            if endpoint.username is not None or endpoint.password is not None:
                raise ValueError(
                    f"ORCHESTRATOR_{field.upper()} must not embed credentials"
                )
        bucket = values["s3_bucket"]
        if (
            not re.fullmatch(r"[a-z0-9][a-z0-9.-]{1,61}[a-z0-9]", bucket)
            or ".." in bucket
            or ".-" in bucket
            or "-." in bucket
            or re.fullmatch(r"\d+\.\d+\.\d+\.\d+", bucket)
        ):
            raise ValueError("ORCHESTRATOR_S3_BUCKET must be a valid bucket name")
        try:
            argv: object = json.loads(values["runtime_argv"])
        except ValueError:
            raise ValueError(
                "ORCHESTRATOR_RUNTIME_ARGV must be a JSON argument array"
            ) from None
        if (
            not isinstance(argv, list)
            or not argv
            or any(not isinstance(arg, str) or "\0" in arg for arg in argv)
            or not argv[0].strip()
        ):
            raise ValueError(
                "ORCHESTRATOR_RUNTIME_ARGV requires a nonblank executable "
                "and string arguments without NUL"
            )
        roots = {
            field: _root(values[field], field)
            for field in ("workspace_root", "beads_workspace_root", "skill_root")
        }
        root_items = list(roots.items())
        for index, (field, root) in enumerate(root_items):
            for other_field, other_root in root_items[index + 1:]:
                if root.is_relative_to(other_root) or other_root.is_relative_to(root):
                    raise ValueError(
                        f"ORCHESTRATOR_{field.upper()} and "
                        f"ORCHESTRATOR_{other_field.upper()} must be disjoint roots"
                    )
        try:
            actor_id = UUID(values["operator_actor_id"])
        except ValueError:
            raise ValueError(
                "ORCHESTRATOR_OPERATOR_ACTOR_ID must be a UUID"
            ) from None
        return cls(
            database_url=DatabaseURL(SecretStr(values["database_url"])),
            prefect_database_url=DatabaseURL(SecretStr(values["prefect_database_url"])),
            prefect_api_url=values["prefect_api_url"],
            s3_endpoint_url=values["s3_endpoint_url"],
            s3_bucket=bucket,
            s3_access_key_id=SecretStr(values["s3_access_key_id"]),
            s3_secret_access_key=SecretStr(values["s3_secret_access_key"]),
            runtime_argv=tuple(argv),
            workspace_root=roots["workspace_root"],
            beads_workspace_root=roots["beads_workspace_root"],
            skill_root=roots["skill_root"],
            operator_username=values["operator_username"],
            operator_password=SecretStr(values["operator_password"]),
            operator_actor_id=actor_id,
        )

    def __repr__(self) -> str:
        """Keep credentials and potentially secret argument values out of logs."""
        return "Settings([REDACTED])"
