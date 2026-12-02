"""Real disposable PostgreSQL, SeaweedFS and Prefect software-test services.

Run directly with ``python tests/fixtures/services.py --evidence PATH`` from the
backend directory. Evidence excludes credentials. No application implementation
is simulated: the application fixture is its own PostgreSQL database/protocol.
"""

from __future__ import annotations

import argparse
import base64
import hashlib
import json
import platform
import secrets
import subprocess
import tempfile
import time
import urllib.request
from collections.abc import Callable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Self
from uuid import uuid4

import boto3
import psycopg
from botocore.config import Config
from psycopg import sql

IMAGES = {
    "postgres": "postgres:16.6-alpine",
    "s3": "chrislusf/seaweedfs:4.56",
    "prefect": "prefecthq/prefect:3.6.17-python3.12",
}
LABEL = "org.safetycomponent.fixture-run"


class FixtureError(RuntimeError):
    """A blocked or failed infrastructure check, never a successful skip."""


class ServiceStack:
    """Own only registered Docker IDs carrying this invocation's unique label."""

    def __init__(
        self,
        workspace: Path,
        *,
        pull_timeout: float = 600,
        readiness_timeout: float = 180,
    ) -> None:
        """Configure independent pull/readiness budgets without starting services."""
        self.workspace = workspace.resolve()
        self.run_id = f"f005-{uuid4().hex}"
        self.pull_timeout = pull_timeout
        self.readiness_timeout = readiness_timeout
        self.resources: list[tuple[str, str]] = []
        self.containers: dict[str, str] = {}
        self.image_ids: dict[str, str] = {}
        self.passwords = {
            key: secrets.token_hex(24) for key in ("admin", "app", "prefect")
        }
        self.access_key = secrets.token_hex(12)
        self.secret_key = secrets.token_hex(24)
        self.prefect_auth = f"fixture:{secrets.token_hex(24)}"
        self.application_dsn = ""
        self.prefect_url = ""
        self.s3_endpoint = ""
        self.evidence: dict[str, Any] = {
            "run_id": self.run_id,
            "images": {},
            "checks": {},
            "python": platform.python_version(),
            "cleanup": "NOT_RUN",
            "started_at": datetime.now(UTC).isoformat(),
            "expected": (
                "Real PG/S3/Prefect retain probe records after restart; app cannot "
                "connect to Prefect DB; all registered owned resources are removed"
            ),
            "requirements": [
                "F005-SW-003",
                "F005-SW-018",
                "F005-SW-020",
                "F005-SW-023",
            ],
            "scope": "fixture self-check; does not qualify application requirements",
        }

    def _docker(self, *args: str, timeout: float = 60) -> str:
        try:
            result = subprocess.run(
                ["docker", *args],
                shell=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                errors="replace",
                timeout=timeout,
                check=False,
            )
        except (OSError, subprocess.TimeoutExpired) as exc:
            raise FixtureError(f"Docker {args[0]} unavailable/timed out") from exc
        if result.returncode:
            # Docker diagnostics may contain environment values or DB URLs.
            message = result.stderr
            for value in [*self.passwords.values(), self.secret_key, self.prefect_auth]:
                message = message.replace(value, "[REDACTED]")
            raise FixtureError(f"Docker {args[0]} failed: {message[-2000:]}")
        return result.stdout.strip()

    def _owned(self, kind: str, identity: str) -> bool:
        info = json.loads(self._docker(kind, "inspect", identity))[0]
        labels = (
            info["Config"].get("Labels", {})
            if kind == "container"
            else info.get("Labels", {})
        )
        return bool(labels.get(LABEL) == self.run_id)

    def _register(self, kind: str, identity: str) -> str:
        self.resources.append((kind, identity))
        self.evidence.setdefault("resources", []).append({"kind": kind, "id": identity})
        return identity

    def _volume(self, name: str) -> str:
        return self._register(
            "volume",
            self._docker(
                "volume",
                "create",
                "--label",
                f"{LABEL}={self.run_id}",
                f"{self.run_id}-{name}",
            ),
        )

    def _container(
        self,
        name: str,
        port: int,
        env: dict[str, str],
        arguments: list[str],
        mounts: list[str],
    ) -> str:
        env_file = self.workspace / f"{name}.env"
        env_file.write_text(
            "\n".join(f"{key}={value}" for key, value in env.items()), encoding="utf-8"
        )
        options = [
            "create",
            "--name",
            f"{self.run_id}-{name}",
            "--label",
            f"{LABEL}={self.run_id}",
            "--network",
            self.network,
            "--network-alias",
            name,
            "--publish",
            f"127.0.0.1::{port}",
            "--env-file",
            str(env_file),
        ]
        for mount in mounts:
            options.extend(["--mount", mount])
        identity = self._register(
            "container", self._docker(*options, self.image_ids[name], *arguments)
        )
        self.containers[name] = identity
        self._docker("start", identity)
        binding = json.loads(self._docker("container", "inspect", identity))[0][
            "NetworkSettings"
        ]["Ports"][f"{port}/tcp"][0]
        if binding["HostIp"] != "127.0.0.1":
            raise FixtureError("Service published outside loopback")
        return f"127.0.0.1:{binding['HostPort']}"

    def _wait(self, name: str, probe: Callable[[], object]) -> None:
        deadline = time.monotonic() + self.readiness_timeout
        while True:
            try:
                probe()
                return
            except Exception as exc:
                if time.monotonic() >= deadline:
                    raise FixtureError(
                        f"{name} readiness failed ({type(exc).__name__})"
                    ) from None
                time.sleep(0.5)

    def __enter__(self) -> Self:
        """Pull exact tags, record actual digests, then provision dedicated services."""
        self.workspace.mkdir(parents=True, exist_ok=False)
        try:
            self.evidence["docker"] = self._docker(
                "version", "--format", "{{.Server.Version}}"
            )
            for name, image in IMAGES.items():
                started = time.monotonic()
                self._docker("pull", image, timeout=self.pull_timeout)
                info = json.loads(self._docker("image", "inspect", image))[0]
                if not info["RepoDigests"]:
                    raise FixtureError(f"Missing actual registry digest for {image}")
                self.image_ids[name] = info["Id"]
                self.evidence["images"][name] = {
                    "tag": image,
                    "id": info["Id"],
                    "digests": info["RepoDigests"],
                    "pull_seconds": round(time.monotonic() - started, 3),
                }
            self.network = self._register(
                "network",
                self._docker(
                    "network",
                    "create",
                    "--label",
                    f"{LABEL}={self.run_id}",
                    self.run_id,
                ),
            )
            pg_address = self._container(
                "postgres",
                5432,
                {
                    "POSTGRES_USER": "fixture_admin",
                    "POSTGRES_PASSWORD": self.passwords["admin"],
                    "POSTGRES_DB": "postgres",
                    "POSTGRES_INITDB_ARGS": "--auth-host=scram-sha-256",
                },
                [],
                [
                    f"type=volume,source={self._volume('postgres')},target=/var/lib/postgresql/data"
                ],
            )
            admin_dsn = f"postgresql://fixture_admin:{self.passwords['admin']}@{pg_address}/postgres"

            def pg_ready() -> None:
                with psycopg.connect(admin_dsn, connect_timeout=2):
                    pass

            self._wait("PostgreSQL", pg_ready)
            with psycopg.connect(admin_dsn, autocommit=True) as conn:
                for role in ("app", "prefect"):
                    conn.execute(
                        sql.SQL("CREATE ROLE {} LOGIN PASSWORD {}").format(
                            sql.Identifier(role),
                            sql.Literal(self.passwords[role]),
                        )
                    )
                    conn.execute(
                        sql.SQL("CREATE DATABASE {} OWNER {}").format(
                            sql.Identifier(role),
                            sql.Identifier(role),
                        )
                    )
                    conn.execute(
                        sql.SQL("REVOKE CONNECT ON DATABASE {} FROM PUBLIC").format(
                            sql.Identifier(role)
                        )
                    )
            self.application_dsn = (
                f"postgresql://app:{self.passwords['app']}@{pg_address}/app"
            )
            s3_address = self._container(
                "s3",
                8333,
                {
                    "AWS_ACCESS_KEY_ID": self.access_key,
                    "AWS_SECRET_ACCESS_KEY": self.secret_key,
                },
                ["mini", "-dir=/data", "-ip=s3"],
                [f"type=volume,source={self._volume('s3')},target=/data"],
            )
            self.s3_endpoint = f"http://{s3_address}"
            self._wait("S3", lambda: self.s3_client().list_buckets())
            prefect_address = self._container(
                "prefect",
                4200,
                {
                    "PREFECT_API_DATABASE_CONNECTION_URL": f"postgresql+asyncpg://prefect:{self.passwords['prefect']}@postgres:5432/prefect",
                    "PREFECT_SERVER_API_AUTH_STRING": self.prefect_auth,
                    "PREFECT_SERVER_ANALYTICS_ENABLED": "false",
                    "PREFECT_UI_ENABLED": "false",
                },
                ["prefect", "server", "start", "--host", "0.0.0.0"],
                [],
            )
            self.prefect_url = f"http://{prefect_address}/api"
            self._wait("Prefect", lambda: self.prefect_request("GET", "/health"))
            self.evidence["configuration_sha256"] = hashlib.sha256(
                json.dumps(
                    {
                        "images": self.image_ids,
                        "databases": ["app", "prefect"],
                        "s3": "mini:/data",
                        "auth": "random-per-run",
                        "bind": "loopback",
                    },
                    sort_keys=True,
                ).encode()
            ).hexdigest()
            return self
        except BaseException:
            self.close()
            raise

    def s3_client(self) -> Any:
        """Return an authenticated local-only S3 protocol client with bounded IO."""
        return boto3.client(
            "s3",
            endpoint_url=self.s3_endpoint,
            aws_access_key_id=self.access_key,
            aws_secret_access_key=self.secret_key,
            region_name="us-east-1",
            config=Config(
                connect_timeout=2,
                read_timeout=3,
                retries={"max_attempts": 0},
                s3={"addressing_style": "path"},
            ),
        )

    def prefect_request(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
    ) -> Any:
        """Call the dedicated Prefect API with its per-run Basic credentials."""
        token = base64.b64encode(self.prefect_auth.encode()).decode()
        request = urllib.request.Request(
            self.prefect_url + path,
            method=method,
            data=None if body is None else json.dumps(body).encode(),
            headers={
                "Authorization": f"Basic {token}",
                "Content-Type": "application/json",
            },
        )
        with urllib.request.urlopen(request, timeout=5) as response:
            data = response.read()
        return json.loads(data) if data else None

    def restart(self, name: str) -> None:
        """Restart one owned service, retaining its registered persistent volume."""
        identity = self.containers[name]
        if not self._owned("container", identity):
            raise FixtureError("Refusing restart: fixture ownership mismatch")
        self._docker("restart", identity, timeout=90)
        # Docker may reassign an ephemeral host port on restart.
        port = {"postgres": 5432, "s3": 8333, "prefect": 4200}[name]
        binding = json.loads(self._docker("container", "inspect", identity))[0][
            "NetworkSettings"
        ]["Ports"][f"{port}/tcp"][0]
        if binding["HostIp"] != "127.0.0.1":
            raise FixtureError("Restart published outside loopback")
        address = f"127.0.0.1:{binding['HostPort']}"
        if name == "postgres":
            self.application_dsn = (
                f"postgresql://app:{self.passwords['app']}@{address}/app"
            )

            def probe() -> None:
                with psycopg.connect(self.application_dsn, connect_timeout=2):
                    pass

            self._wait(name, probe)
        elif name == "s3":
            self.s3_endpoint = f"http://{address}"
            self._wait(name, lambda: self.s3_client().list_buckets())
        else:
            self.prefect_url = f"http://{address}/api"
            self._wait(name, lambda: self.prefect_request("GET", "/health"))

    def close(self) -> None:
        """Remove only registered IDs with matching labels, never global cleanup."""
        errors: list[str] = []
        remaining: list[tuple[str, str]] = []
        for kind, identity in reversed(self.resources):
            try:
                if not self._owned(kind, identity):
                    raise FixtureError("Ownership mismatch")
                if kind == "container":
                    self._docker("rm", "--force", identity)
                else:
                    self._docker(kind, "rm", identity)
            except Exception as exc:
                errors.append(f"{kind}:{identity}:{type(exc).__name__}")
                remaining.append((kind, identity))
        self.resources = list(reversed(remaining))
        for name in ("postgres", "s3", "prefect"):
            (self.workspace / f"{name}.env").unlink(missing_ok=True)
        self.evidence["cleanup"] = "FAIL" if errors else "PASS"
        self.evidence["cleanup_errors"] = errors
        self.evidence["finished_at"] = datetime.now(UTC).isoformat()
        if errors:
            raise FixtureError(f"Fixture cleanup failed: {errors}")

    def __exit__(self, *_: object) -> None:
        """Clean owned resources even after a failed test."""
        self.close()

    def self_check(self) -> None:
        """Verify actual protocol persistence and restart recovery."""
        checks = self.evidence["checks"]
        with psycopg.connect(self.application_dsn) as conn:
            conn.execute(
                "CREATE TABLE fixture_probe "
                "(id integer PRIMARY KEY, value text NOT NULL)"
            )
            conn.execute("INSERT INTO fixture_probe VALUES (1, 'durable')")
        s3 = self.s3_client()
        s3.create_bucket(Bucket="fixture-evidence")
        payload = b"F005 dedicated durable fixture"
        s3.put_object(Bucket="fixture-evidence", Key="probe", Body=payload)
        flow = self.prefect_request("POST", "/flows/", {"name": self.run_id})
        flow_id = flow["id"]
        for name in ("postgres", "s3", "prefect"):
            self.restart(name)
        with psycopg.connect(self.application_dsn) as conn:
            assert conn.execute(
                "SELECT value FROM fixture_probe WHERE id=1"
            ).fetchone() == ("durable",)
            version = conn.execute("SHOW server_version").fetchone()
            assert version is not None
            checks["postgres_version"] = version[0]
        assert (
            self.s3_client()
            .get_object(Bucket="fixture-evidence", Key="probe")["Body"]
            .read()
            == payload
        )
        assert self.prefect_request("GET", f"/flows/{flow_id}")["id"] == flow_id
        checks["protocol_persistence_restart"] = "PASS"
        # Application cannot authenticate to Prefect's private database.
        forbidden = self.application_dsn.rsplit("/", 1)[0] + "/prefect"
        try:
            with psycopg.connect(forbidden, connect_timeout=2):
                pass
        except psycopg.OperationalError:
            checks["database_isolation"] = "PASS"
        else:
            raise AssertionError("Application user accessed Prefect database")
        checks["prefect_version"] = self._docker(
            "exec", self.containers["prefect"], "prefect", "version"
        )
        checks["s3_version"] = self._docker(
            "exec", self.containers["s3"], "weed", "version"
        )


def main() -> int:
    """Persist redacted PASS/FAIL evidence after cleanup, including failed setup."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--evidence", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="f005-selfcheck-") as temporary:
        stack = ServiceStack(Path(temporary) / "services")
        try:
            with stack:
                stack.self_check()
            stack.evidence["verdict"] = "PASS"
        except Exception as exc:
            stack.evidence["verdict"] = "FAIL"
            failure = f"{type(exc).__name__}: {exc}"
            for value in [
                *stack.passwords.values(),
                stack.secret_key,
                stack.prefect_auth,
            ]:
                failure = failure.replace(value, "[REDACTED]")
            stack.evidence["failure"] = failure
        args.evidence.parent.mkdir(parents=True, exist_ok=True)
        args.evidence.write_text(json.dumps(stack.evidence, indent=2), encoding="utf-8")
        print(json.dumps(stack.evidence, indent=2))
        return 0 if stack.evidence["verdict"] == "PASS" else 1


if __name__ == "__main__":
    raise SystemExit(main())
