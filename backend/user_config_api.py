#!/usr/bin/env python3
"""Serve the installation-owned SafetyComponent configuration to its UI."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import tempfile
import threading
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any, Callable

import yaml
from pydantic import ValidationError

from build_app_config import SYSTEM_CONFIG_PATH, compile_config, heating_runtime_policy, load_mapping
from build_appdaemon_config import CORE_CONFIG_URL, fetch_core_config
from configuration_model import validate_user_configuration_v2
from components.core.functional_safety_diagnostics import (
    DEFAULT_FUNCTIONAL_SAFETY_DIAGNOSTICS_PATH,
    DIAGNOSTICS_SCHEMA_VERSION,
    FunctionalSafetyDiagnosticsStore,
    JsonFunctionalSafetyDiagnosticsStore,
)
from components.external_apis.core.configuration import export_provider_catalogue, resolve_provider_bindings
from components.external_apis.home_assistant_state import HomeAssistantStateProvider
from components.external_apis.supervisor_app import own_app_slug
from components.safetycomponents.heating.qualification import saved_heating_qualification


DEFAULT_USER_CONFIG_PATH = Path("/config/user_config.yml")
EXAMPLE_USER_CONFIG_PATH = (
    Path(__file__).resolve().parent / "config" / "user_config.example.yml"
)
ABSENT_REVISION = "absent"
MAX_REQUEST_BYTES = 512 * 1024


class RevisionConflictError(ValueError):
    """Raised when a client attempts to overwrite a newer configuration."""


def configuration_error_payload(error: Exception) -> dict[str, Any]:
    """Preserve error envelopes with bounded structured validation details."""

    payload: dict[str, Any] = {"error": "invalid_configuration", "message": str(error)}
    records = getattr(error, "field_errors", None)
    current: BaseException | None = error
    while not records and current is not None:
        if isinstance(current, ValidationError):
            records = [
                {"path": ["user_config", *issue["loc"]],
                 "code": "unknown_field" if issue["type"] == "extra_forbidden" else "invalid_value",
                 "message": issue["msg"]}
                for issue in current.errors(include_input=False)[:32]
            ]
            break
        current = current.__cause__
    if records:
        payload["field_errors"] = [
            {"path": [part[:128] if isinstance(part, str) else part for part in record["path"][:16]],
             "code": str(record["code"])[:128], "message": str(record["message"])[:512]}
            for record in records[:32]
        ]
    return payload


class UserConfigStore:
    """Read, validate, and atomically replace the installation configuration."""

    def __init__(
        self,
        user_path: Path = DEFAULT_USER_CONFIG_PATH,
        system_path: Path = SYSTEM_CONFIG_PATH,
        example_path: Path = EXAMPLE_USER_CONFIG_PATH,
        home_assistant_config_provider: Callable[[], dict[str, Any]] | None = None,
    ) -> None:
        self.user_path = user_path
        self.system_path = system_path
        self.example_path = example_path
        self.home_assistant_config_provider = (
            home_assistant_config_provider or self._fetch_home_assistant_config
        )
        self._write_lock = threading.Lock()

    @staticmethod
    def _fetch_home_assistant_config() -> dict[str, Any]:
        """Read current HA coordinates when validating an installation draft."""

        token = os.environ.get("SUPERVISOR_TOKEN")
        if not token:
            raise ValueError("SUPERVISOR_TOKEN is required for Home Assistant location")
        return fetch_core_config(CORE_CONFIG_URL, token)

    def read(self) -> dict[str, Any]:
        """Return the editable user configuration and its content revision."""

        setup_required = not self.user_path.exists()
        raw = (self.example_path if setup_required else self.user_path).read_bytes()
        validation_error: str | None = None
        document: Any = None
        try:
            document = yaml.safe_load(raw)
            if not isinstance(document, dict) or not isinstance(
                document.get("user_config"), dict
            ):
                raise ValueError("user_config.yml must contain a user_config mapping")
            validate_user_configuration_v2(document["user_config"])
            user_config = document["user_config"]
        except (ValueError, yaml.YAMLError) as exc:
            if setup_required:
                raise
            validation_error = str(exc)
            if isinstance(document, dict) and isinstance(
                document.get("user_config"), dict
            ):
                user_config = document["user_config"]
            else:
                example = yaml.safe_load(self.example_path.read_text(encoding="utf-8"))
                user_config = example["user_config"]

        system = load_mapping(self.system_path)
        calibration = system.get("calibration", {})
        runtime = system.get("runtime_cfg", {})
        provider_defaults = runtime.get("providers", {})
        temperature = calibration.get("temperature", {})
        safety_door = calibration.get("safety_door", {})
        entity_monitor = calibration.get("entity_monitor", {})
        external_hazard = calibration.get("external_hazard", {})
        if validation_error is None:
            try:
                resolve_provider_bindings(
                    provider_defaults,
                    user_config.get("external_sources", {}),
                    user_config.get("provider_parameters", {}),
                    user_config.get("installation", {}).get("site", {}) or {},
                    component_enabled=bool(user_config.get("components_enabled", {}).get("ExternalHazardComponent", False)),
                )
            except ValueError as exc:
                validation_error = str(exc)
        system_defaults = {
            "functional_safety": calibration.get("functional_safety", {}),
            "detector_profiles": sorted(
                calibration.get("internal_environmental_hazard", {})
                .get("profiles", {})
                .keys()
            ),
            "temperature": {
                key: temperature[key]
                for key in ("default_low_temperature_c", "default_high_temperature_c")
                if key in temperature
            },
            "safety_door": {
                "default_timeout_seconds": safety_door.get("default_timeout_seconds")
            },
            "entity_monitor": {
                key: entity_monitor[key]
                for key in (
                    "default_startup_grace_seconds",
                    "default_evaluation_interval_seconds",
                )
                if key in entity_monitor
            },
            "external_hazard": {
                "provider_metadata_version": 2,
                "provider_plugins": export_provider_catalogue(provider_defaults),
                "weather": {
                    key: value
                    for key, value in external_hazard.get("weather", {}).items()
                    if key.startswith("default_")
                },
                "outdoor_air_quality": {
                    "default_warning_at": external_hazard.get(
                        "outdoor_air_quality", {}
                    ).get("default_warning_at")
                },
            },
        }

        return {
            "user_config": user_config,
            "template_user_config": load_mapping(self.example_path)["user_config"],
            "system_defaults": system_defaults,
            "heating_qualification": saved_heating_qualification(
                heating_runtime_policy(
                    calibration.get("heating_system_monitor", {}),
                    runtime.get("notification", {}).get("retry", {}).get("deadlines_seconds", {}),
                ),
                (user_config.get("installation") or {}).get("heating_systems", {}),
                enabled=bool((user_config.get("components_enabled") or {}).get("HeatingSystemMonitorComponent", False)),
            ) if validation_error is None else {"schema_version": 1, "source": "saved", "error": "invalid_configuration"},
            "revision": ABSENT_REVISION if setup_required else self._revision(raw),
            "restart_required": False,
            "setup_required": setup_required,
            "validation_error": validation_error,
        }

    def import_yaml(self, source: str) -> dict[str, Any]:
        """Validate an uploaded v2 YAML document without persisting it."""

        document = yaml.safe_load(source)
        if not isinstance(document, dict) or set(document) != {"user_config"}:
            raise ValueError("YAML must contain only a user_config mapping")
        user_config = document["user_config"]
        if not isinstance(user_config, dict):
            raise ValueError("user_config must be a mapping")
        validate_user_configuration_v2(user_config)
        self._validate_with_compiler(document)
        return {"user_config": user_config}

    def save(
        self, user_config: dict[str, Any], expected_revision: str
    ) -> dict[str, Any]:
        """Validate and atomically save one revision without changing system policy."""

        with self._write_lock:
            exists = self.user_path.exists()
            current_raw = self.user_path.read_bytes() if exists else None
            current_mode = self.user_path.stat().st_mode & 0o777 if exists else 0o600
            current_revision = (
                self._revision(current_raw)
                if current_raw is not None
                else ABSENT_REVISION
            )
            if expected_revision != current_revision:
                raise RevisionConflictError(
                    "Configuration changed since it was opened; reload before saving"
                )

            validated = validate_user_configuration_v2(user_config)
            document = {
                "user_config": validated.model_dump(
                    exclude_none=True, exclude_unset=True
                )
            }
            rendered = yaml.safe_dump(
                document,
                allow_unicode=True,
                default_flow_style=False,
                sort_keys=False,
            ).encode("utf-8")

            self.user_path.parent.mkdir(parents=True, exist_ok=True)
            candidate_path: Path | None = None
            try:
                with tempfile.NamedTemporaryFile(
                    mode="wb",
                    dir=self.user_path.parent,
                    prefix=".user_config.",
                    suffix=".yml",
                    delete=False,
                ) as candidate:
                    candidate.write(rendered)
                    candidate.flush()
                    os.fsync(candidate.fileno())
                    candidate_path = Path(candidate.name)
                os.chmod(candidate_path, current_mode)

                # Exercise the same compiler used during App startup before replacing
                # the persisted source. This validates both source layers together.
                compile_config(
                    system_path=self.system_path,
                    user_path=candidate_path,
                    home_assistant_config=self.home_assistant_config_provider(),
                )
                latest_raw = (
                    self.user_path.read_bytes() if self.user_path.exists() else None
                )
                if latest_raw != current_raw:
                    raise RevisionConflictError(
                        "Configuration changed during validation; reload before saving"
                    )
                os.replace(candidate_path, self.user_path)
                candidate_path = None
            finally:
                if candidate_path is not None:
                    candidate_path.unlink(missing_ok=True)

        return {
            "user_config": document["user_config"],
            "revision": self._revision(rendered),
            "restart_required": True,
            "setup_required": False,
        }

    def restart_target(self, expected_revision: str) -> dict[str, str]:
        """Validate the saved revision and return only this App's restart target."""
        with self._write_lock:
            if not self.user_path.exists():
                raise ValueError("Save a valid installation configuration before restart")
            raw = self.user_path.read_bytes()
            if expected_revision != self._revision(raw):
                raise RevisionConflictError("Configuration changed; reload before restarting")
            compile_config(
                system_path=self.system_path,
                user_path=self.user_path,
                home_assistant_config=self.home_assistant_config_provider(),
            )
            slug = own_app_slug()
            if self.user_path.read_bytes() != raw:
                raise RevisionConflictError("Configuration changed during restart validation")
        return {"app_slug": slug}

    def _validate_with_compiler(self, document: dict[str, Any]) -> None:
        """Compile a temporary candidate without touching the installation file."""

        with tempfile.TemporaryDirectory() as directory:
            candidate_path = Path(directory) / "user_config.yml"
            candidate_path.write_text(
                yaml.safe_dump(document, allow_unicode=True, sort_keys=False),
                encoding="utf-8",
            )
            compile_config(
                system_path=self.system_path,
                user_path=candidate_path,
                home_assistant_config=self.home_assistant_config_provider(),
            )

    @staticmethod
    def _revision(raw: bytes) -> str:
        return hashlib.sha256(raw).hexdigest()


class UserConfigRequestHandler(BaseHTTPRequestHandler):
    """Expose a same-origin JSON API for the Safety Home configuration page."""

    store: UserConfigStore
    diagnostics_store: FunctionalSafetyDiagnosticsStore = (
        JsonFunctionalSafetyDiagnosticsStore()
    )
    server_version = "SafetyComponentConfig/1"

    def do_GET(self) -> None:  # noqa: N802 - stdlib handler contract
        if self.path.rstrip("/") == "/api/functional-safety":
            self._send_functional_safety_diagnostics()
            return
        if self.path.rstrip("/") == "/api/batteries":
            provider = HomeAssistantStateProvider.from_environment()
            inventory = provider.discover_batteries() if provider else {"status": "error", "devices": []}
            self._send_json(HTTPStatus.OK, inventory)
            return
        if self.path.rstrip("/") != "/api/config":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        try:
            self._send_json(HTTPStatus.OK, self.store.read())
        except (OSError, ValueError, yaml.YAMLError) as exc:
            self._send_json(
                HTTPStatus.INTERNAL_SERVER_ERROR,
                {"error": "configuration_unavailable", "message": str(exc)},
            )

    def _send_functional_safety_diagnostics(self) -> None:
        """Return the monitor's full snapshot without involving HA Recorder."""

        try:
            payload = self.diagnostics_store.load()
            if not payload:
                raise ValueError("functional safety diagnostics not evaluated yet")
            if payload.get("schema_version") != DIAGNOSTICS_SCHEMA_VERSION:
                raise ValueError("unsupported functional safety diagnostics schema")
            if payload.get("overall_state") not in {
                "observed",
                "attention",
                "unknown",
            }:
                raise ValueError("invalid functional safety overall state")
            if not isinstance(payload.get("generated_at"), str) or not isinstance(
                payload.get("diagnostics"), dict
            ):
                raise ValueError("invalid functional safety diagnostics snapshot")
        except (OSError, ValueError, json.JSONDecodeError) as exc:
            self._send_json(
                HTTPStatus.SERVICE_UNAVAILABLE,
                {"error": "functional_safety_unavailable", "message": str(exc)},
            )
            return
        self._send_json(HTTPStatus.OK, payload)

    def do_PUT(self) -> None:  # noqa: N802 - stdlib handler contract
        if self.path.rstrip("/") != "/api/config":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        try:
            payload = self._read_payload()
            user_config = payload.get("user_config")
            revision = payload.get("revision")
            if not isinstance(user_config, dict) or not isinstance(revision, str):
                raise ValueError("user_config and revision are required")
            saved = self.store.save(user_config, revision)
        except RevisionConflictError as exc:
            self._send_json(
                HTTPStatus.CONFLICT,
                {"error": "revision_conflict", "message": str(exc)},
            )
            return
        except (json.JSONDecodeError, OSError, ValueError, yaml.YAMLError) as exc:
            self._send_json(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                configuration_error_payload(exc),
            )
            return

        self._send_json(HTTPStatus.OK, saved)

    def do_POST(self) -> None:  # noqa: N802 - stdlib handler contract
        if self.path.rstrip("/") == "/api/config/restart-target":
            self._prepare_restart()
            return
        if self.path.rstrip("/") != "/api/config/import":
            self._send_json(HTTPStatus.NOT_FOUND, {"error": "not_found"})
            return
        try:
            payload = self._read_payload()
            source = payload.get("yaml")
            if not isinstance(source, str):
                raise ValueError("yaml must be a string")
            imported = self.store.import_yaml(source)
        except (json.JSONDecodeError, OSError, ValueError, yaml.YAMLError) as exc:
            self._send_json(
                HTTPStatus.UNPROCESSABLE_ENTITY,
                configuration_error_payload(exc),
            )
            return
        self._send_json(HTTPStatus.OK, imported)

    def _prepare_restart(self) -> None:
        """Prepare an explicitly confirmed restart; HA performs the admin action."""
        try:
            if self.headers.get_content_type() != "application/json":
                raise ValueError("application/json is required")
            payload = self._read_payload()
            revision = payload.get("revision")
            if payload.get("confirmed") is not True or not isinstance(revision, str):
                raise ValueError("Explicit confirmation and saved revision are required")
            target = self.store.restart_target(revision)
        except RevisionConflictError as exc:
            self._send_json(HTTPStatus.CONFLICT, {"error": "revision_conflict", "message": str(exc)})
            return
        except RuntimeError:
            self._send_json(HTTPStatus.SERVICE_UNAVAILABLE, {"error": "restart_unavailable"})
            return
        except (OSError, ValueError, yaml.YAMLError):
            self._send_json(HTTPStatus.UNPROCESSABLE_ENTITY, {"error": "invalid_saved_configuration"})
            return
        self._send_json(HTTPStatus.OK, target)

    def _read_payload(self) -> dict[str, Any]:
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Invalid Content-Length") from exc
        if not 0 < content_length <= MAX_REQUEST_BYTES:
            raise ValueError("Request body must be between 1 and 524288 bytes")
        payload = json.loads(self.rfile.read(content_length))
        if not isinstance(payload, dict):
            raise ValueError("Request body must be an object")
        return payload

    def log_message(self, format: str, *args: Any) -> None:
        """Write concise access messages to the container log."""

        print(f"config-api: {self.address_string()} - {format % args}", flush=True)

    def _send_json(self, status: HTTPStatus, payload: dict[str, Any]) -> None:
        body = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode(
            "utf-8"
        )
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


class ConfigurationHttpServer(ThreadingHTTPServer):
    """Threaded loopback server that can restart without a socket delay."""

    allow_reuse_address = True
    daemon_threads = True


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, default=8100)
    parser.add_argument("--user", type=Path, default=DEFAULT_USER_CONFIG_PATH)
    parser.add_argument("--system", type=Path, default=SYSTEM_CONFIG_PATH)
    parser.add_argument(
        "--functional-safety-diagnostics",
        type=Path,
        default=DEFAULT_FUNCTIONAL_SAFETY_DIAGNOSTICS_PATH,
    )
    args = parser.parse_args()

    UserConfigRequestHandler.store = UserConfigStore(args.user, args.system)
    UserConfigRequestHandler.diagnostics_store = JsonFunctionalSafetyDiagnosticsStore(
        args.functional_safety_diagnostics
    )
    server = ConfigurationHttpServer((args.host, args.port), UserConfigRequestHandler)
    print(f"config-api: listening on {args.host}:{args.port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
