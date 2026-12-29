"""Synthetic, product-neutral heating installations for acceptance tests."""

from collections.abc import Callable, Mapping
from concurrent.futures import Future
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from unittest.mock import Mock

from components.core.sqlite_state_store import SqliteStateStore
from components.safetycomponents.heating.schema import HeatingConfig, HeatingInput


@dataclass
class HeatingClock:
    wall: float = 100.0
    monotonic: float = 100.0

    def advance(self, seconds: float, *, observed: bool = True) -> None:
        """Advance wall time alone to simulate an unobserved restart interval."""
        self.wall += seconds
        if observed:
            self.monotonic += seconds

    def now(self) -> datetime:
        """Supply the current timestamp to the component."""
        return datetime.fromtimestamp(self.wall, timezone.utc)


class ControlledHeatingExecutor:
    """Keep the submitted write blocked until the test completes it."""

    def __init__(self) -> None:
        self.pending: tuple[Future[Any], Callable[..., Any], tuple[Any, ...]] | None = (
            None
        )

    def submit(self, job: Callable[..., Any], *args: Any) -> Future[Any]:
        assert self.pending is None
        future: Future[Any] = Future()
        self.pending = future, job, args
        return future

    def finish(self) -> None:
        assert self.pending is not None
        future, job, args = self.pending
        self.pending = None
        try:
            future.set_result(job(*args))
        except Exception as error:
            future.set_exception(error)


class ImmediateHeatingExecutor(ControlledHeatingExecutor):
    """Complete checkpoint work deterministically in application startup fixtures."""

    def submit(self, job: Callable[..., Any], *args: Any) -> Future[Any]:
        future = super().submit(job, *args)
        self.finish()
        return future


@dataclass
class FaultingHeatingStore:
    """Inject storage errors around a temporary real SQLite namespace."""

    storage: SqliteStateStore
    fail_load: bool = False
    fail_save: bool = False

    def load(self) -> dict[str, Any]:
        if self.fail_load:
            raise OSError("fixture read unavailable")
        return self.storage.load()

    def save(self, payload: Mapping[str, Any]) -> None:
        if self.fail_save:
            raise OSError("fixture write unavailable")
        self.storage.save(payload)


@dataclass
class HeatingPublications:
    """Keep EventBus and Home Assistant service observations in causal order."""

    records: list[tuple[str, dict[str, Any]]] = field(default_factory=list)

    def event(self, **payload: Any) -> None:
        self.records.append(("symptom", payload))

    def service(self, service: str, **payload: Any) -> None:
        self.records.append((service, payload))
        assert service in {"mqtt/publish", "notify/fixture"}, service


@dataclass
class HeatingFixture:
    config: HeatingConfig
    samples: dict[str, dict[str, Any]]
    clock: HeatingClock = field(default_factory=HeatingClock)
    actions: Mock = field(default_factory=Mock)

    def stamp(self) -> None:
        """Represent new physical samples taken at the fixture clock."""
        for sample in self.samples.values():
            sample["attributes"]["sample_at"] = self.clock.wall

    def read(self, entity_id: str, **_kwargs: Any) -> dict[str, Any] | None:
        """Return the configured entity sample without inventing timestamps."""
        return self.samples.get(entity_id)


def fictional_heating(path: Path, *, alternate: bool = False) -> HeatingFixture:
    """Build equivalent facts from different equipment contracts and raw values."""
    prefix = "relay" if alternate else "gateway"
    unit = "°F" if alternate else "°C"
    device_code = "E17" if alternate else "locked"
    healthy_code = "0" if alternate else "ready"
    samples: dict[str, dict[str, Any]] = {}

    def source(
        role: str,
        value: str,
        *,
        kind: str = "measurement",
        group: str = "equipment",
        **options: Any,
    ) -> dict[str, Any]:
        entity_id = f"sensor.{prefix}_{role}"
        samples[entity_id] = {"state": value, "attributes": {"sample_at": 100.0}}
        return HeatingInput.model_validate(
            {
                "entity_id": entity_id,
                "freshness": "source_timestamp",
                "observed_at_attribute": "sample_at",
                "max_age_seconds": 10,
                "evidence_kind": kind,
                "independence_group": group,
                **options,
            }
        ).model_dump()

    on_off = {"on": True, "off": False}
    inputs = {
        "device_status": source(
            "device_status",
            device_code,
            value_map={device_code: "fault", healthy_code: "clear"},
        ),
        "boiler_active": source("boiler_active", "off", value_map=on_off),
        "dhw_active": source("dhw_active", "off", value_map=on_off),
        "flow_temperature": source(
            "flow_temperature", "77" if alternate else "25", unit=unit
        ),
        "requested_flow_temperature": source(
            "requested_flow_temperature",
            "113" if alternate else "45",
            unit=unit,
            kind="intent",
            group="controller",
        ),
        "heat_request": source(
            "heat_request", "on", kind="intent", group="controller", value_map=on_off
        ),
    }
    room = {
        "room_temperature": source(
            "room_temperature", "64.4" if alternate else "18", unit=unit, group="room"
        ),
        "target_temperature": source(
            "target_temperature",
            "69.8" if alternate else "21",
            unit=unit,
            kind="intent",
            group="room",
        ),
        "heating_permitted": source(
            "heating_permitted", "on", kind="intent", group="room", value_map=on_off
        ),
    }
    policy_reference = (
        "Fixture relay firmware 2" if alternate else "Fixture gateway firmware 1"
    )
    status_policy = {
        "evidence_reference": policy_reference,
        "failure_seconds": 5,
        "recovery_seconds": 5,
    }
    policy: dict[str, Any] = {
        "enabled_rules": ["R01", "R02", "R03", "R04"],
        "provenance": policy_reference,
        "device_fault": status_policy,
        "missing_demand": {
            **status_policy,
            "need_on_margin_k": 1,
            "need_off_margin_k": 0.2,
            "request_allowance_seconds": 10,
            "maximum_unresolved_seconds": 120,
            "maximum_input_skew_seconds": 2,
            "independent_need_reference": "fixture room and schedule",
        },
        "no_response": {
            **status_policy,
            "startup_allowance_seconds": 10,
            "maximum_inhibition_seconds": 20,
            "maximum_unresolved_seconds": 120,
            "target_recovery_margin_k": 1,
            "maximum_input_skew_seconds": 2,
            "inhibition_context": "none",
        },
    }
    if not alternate:
        inputs["maintenance_status"] = source(
            "maintenance_status",
            "ready",
            value_map={"ready": "clear", "service": "maintenance"},
        )
        policy["enabled_rules"].append("R13")
        policy["maintenance"] = status_policy

    config = HeatingConfig.model_validate(
        {
            "state_file": str(path),
            "profiles": {"Fixture": policy},
            "systems": {
                "Main": {
                    "friendly_name": "Fixture installation",
                    "profile": "Fixture",
                    "inputs": inputs,
                    "rooms": {
                        "Study": {"friendly_name": "Fixture study", "inputs": room}
                    },
                },
            },
        }
    )
    return HeatingFixture(config, samples)
