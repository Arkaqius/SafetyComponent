"""Startup acceptance for unresolved heating incidents and read-only recovery."""

from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock

import pytest

from build_app_config import compile_config
from components.core.fault_state_policy import FaultEvaluationStatus
from components.core.functional_safety_diagnostics import (
    JsonFunctionalSafetyDiagnosticsStore,
)
from components.core.snapshot_writer import SnapshotWriter
from components.core.types_common import FaultState
from components.safetycomponents.heating.heating_system_monitor_component import (
    HeatingSystemMonitorComponent,
)
from heating_support import (
    HeatingPublications,
    ImmediateHeatingExecutor,
    fictional_heating,
)
from SafetyFunctions import SafetyFunctions


@pytest.fixture
def heating_app(tmp_path, monkeypatch):
    fixture = fictional_heating(tmp_path / "heating.json")
    monkeypatch.setattr(
        HeatingSystemMonitorComponent, "_now", lambda _monitor: fixture.clock.now()
    )
    monkeypatch.setattr(
        HeatingSystemMonitorComponent,
        "_monotonic",
        lambda _monitor: fixture.clock.monotonic,
    )
    monkeypatch.setattr(
        "SafetyFunctions.SafetyHomeApiGateway.start", lambda _self: None
    )
    monkeypatch.setattr(
        "SafetyFunctions.JsonFunctionalSafetyDiagnosticsStore",
        lambda: JsonFunctionalSafetyDiagnosticsStore(
            tmp_path / "functional_safety.json"
        ),
    )
    settings = compile_config(
        user_path=Path(__file__).parents[1] / "config" / "user_config.example.yml",
        home_assistant_config={"latitude": 50.0, "longitude": 20.0},
    )["SafetyFunctions"]
    settings["app_config"]["validation"]["validate_entity_existence"] = False
    settings["app_config"]["fault_evidence"]["state_file"] = str(
        tmp_path / "evidence.json"
    )
    user = settings["user_config"]
    user["components_enabled"] = {key: False for key in user["safety_components"]}
    user["components_enabled"]["HeatingSystemMonitorComponent"] = True
    user["safety_components"]["HeatingSystemMonitorComponent"] = (
        fixture.config.model_dump()
    )
    for section in ("notification", "recovery"):
        user[section]["persistence"]["state_file"] = str(tmp_path / f"{section}.json")
    for key in (
        "battery_fault_catalog_file",
        "periodic_test_state_file",
        "detector_test_state_file",
    ):
        settings["app_config"]["calibration"]["functional_safety"][key] = str(
            tmp_path / f"{key}.json"
        )

    apps = []

    def start(args):
        capture = HeatingPublications()
        app = SafetyFunctions(args=deepcopy(args))
        app._snapshot_writers = {
            "heating_monitor_state": SnapshotWriter(ImmediateHeatingExecutor())
        }
        app.run_in = lambda callback, delay, **kwargs: (callback, delay, kwargs)
        app.get_state = fixture.read
        app.render_template = lambda *_args, **_kwargs: "Fixture"
        app.call_service = capture.service
        app.log = Mock()
        app.initialize()
        assert hasattr(app, "degradation"), app.log.call_args_list
        app.event_bus.subscribe("symptom", capture.event)
        apps.append(app)
        return app, capture

    yield fixture, settings, start
    for app in reversed(apps):
        app.terminate()


@pytest.mark.parametrize(
    "change",
    ["unchanged", "rule", "device_rule", "room", "system", "disabled", "binding"],
)
def test_heating_startup_keeps_the_original_active_fault(heating_app, change):
    fixture, settings, start = heating_app
    fault_id = "HeatingNoResponse"
    symptom_id = "Heating_no_response_Main"
    if change == "device_rule":
        fault_id, symptom_id = "HeatingDeviceFault", "Heating_device_fault_Main"
    elif change == "room":
        fixture.samples["sensor.gateway_heat_request"]["state"] = "off"
        fault_id, symptom_id = (
            "HeatingMissingDemand",
            "Heating_missing_demand_Main_Study",
        )
    app, capture = start(settings)
    monitor = app.sm_modules["HeatingSystemMonitorComponent"]
    for _ in range(5):
        fixture.stamp()
        monitor._tick()
        fixture.clock.advance(5)
    assert monitor._latches[symptom_id].active, (
        monitor._latches[symptom_id],
        monitor._restore_error,
        monitor._save_error,
    )
    original = next(
        details["additional_info"]["incident_id"]
        for kind, details in capture.records
        if kind == "symptom"
        and details["symptom_id"] == symptom_id
        and details["state"] == FaultState.SET
    )
    assert monitor._store.load()["incidents"][fault_id] == original
    fixture.clock.advance(60, observed=False)

    config = settings["user_config"]["safety_components"][
        "HeatingSystemMonitorComponent"
    ]
    if change == "rule":
        config["profiles"]["Fixture"]["enabled_rules"].remove("R04")
        config["profiles"]["Fixture"]["no_response"] = None
    elif change == "device_rule":
        config["profiles"]["Fixture"]["enabled_rules"].remove("R02")
        config["profiles"]["Fixture"]["device_fault"] = None
    elif change == "room":
        # A replacement room with the same signal values owns a different symptom.
        rooms = config["systems"]["Main"]["rooms"]
        rooms["Other"] = rooms.pop("Study")
    elif change == "system":
        config["systems"] = {}
    elif change == "disabled":
        settings["user_config"]["components_enabled"][
            "HeatingSystemMonitorComponent"
        ] = False
        settings["user_config"]["components_enabled"]["EntityMonitorComponent"] = True
    elif change == "binding":
        config["systems"]["Main"]["inputs"]["flow_temperature"]["entity_id"] = (
            "sensor.replacement_flow"
        )

    restored, publications = start(settings)
    assert fault_id in restored.fm.faults
    assert restored.fm.faults[fault_id].evaluation.active
    assert (
        restored.fm.faults[fault_id].evaluation.status
        is FaultEvaluationStatus.UNEVALUABLE
    )
    retained = restored.fm.retained_assertions(fault_id)
    assert any(item["incident_id"] == original for item in retained)
    first_attributes = restored.mqtt_entities.get_attributes(f"sensor.fault_{fault_id}")
    assert first_attributes["active"] is True
    assert any(
        item["incident_id"] == original
        for item in first_attributes["retained_assertions"]
    )
    assert not any(kind.startswith("notify/") for kind, _ in publications.records)
    if change == "unchanged":
        fixture.samples["sensor.gateway_flow_temperature"]["state"] = "unavailable"
        restored_monitor = restored.sm_modules["HeatingSystemMonitorComponent"]
        restored_monitor._tick()
        assert restored.fm.faults[fault_id].evaluation.active
        assert not any(
            kind == "symptom" and details["symptom_id"] == symptom_id
            for kind, details in publications.records
        )
    if change == "binding":
        # A fresh clear from a replacement sharing the symptom name cannot
        # clear the separately bound original contributor.
        restored.fm.clear_symptom(symptom_id, {})
        assert restored.fm.faults[fault_id].evaluation.active
        assert any(
            item["incident_id"] == original
            for item in restored.fm.retained_assertions(fault_id)
        )


def sample_heating(app, fixture, count=1):
    monitor = app.sm_modules["HeatingSystemMonitorComponent"]
    for _ in range(count):
        fixture.stamp()
        monitor._tick()
        fixture.clock.advance(5)
    return monitor


def test_restart_does_not_count_downtime_toward_pending_device_warning(heating_app):
    fixture, settings, start = heating_app
    app, _ = start(settings)
    sample_heating(app, fixture)
    fault_id = "HeatingDeviceFault"
    assert (
        app.fm.faults[fault_id].evaluation.status
        is FaultEvaluationStatus.PENDING_FAILURE
    )
    fixture.clock.advance(600, observed=False)

    restarted, _ = start(settings)
    sample_heating(restarted, fixture)
    assert not restarted.fm.faults[fault_id].evaluation.active
    sample_heating(restarted, fixture)
    assert restarted.fm.faults[fault_id].evaluation.active


def test_restart_preserves_active_device_warning_until_fresh_durable_recovery(
    heating_app,
):
    fixture, settings, start = heating_app
    app, _ = start(settings)
    sample_heating(app, fixture, count=3)
    fault_id = "HeatingDeviceFault"
    assert app.fm.faults[fault_id].evaluation.active
    fixture.samples["sensor.gateway_device_status"]["state"] = "ready"
    sample_heating(app, fixture)
    fixture.clock.advance(600, observed=False)

    restarted, _ = start(settings)
    assert (
        restarted.fm.faults[fault_id].evaluation.status
        is FaultEvaluationStatus.UNEVALUABLE
    )
    sample_heating(restarted, fixture)
    assert restarted.fm.faults[fault_id].evaluation.active
    sample_heating(restarted, fixture, count=3)
    assert restarted.fm.faults[fault_id].evaluation.status is FaultEvaluationStatus.PASS


@pytest.mark.parametrize("latches", ["invalid", {}])
def test_missing_or_corrupt_latches_keep_active_journal_witness(heating_app, latches):
    fixture, settings, start = heating_app
    app, _ = start(settings)
    monitor = sample_heating(app, fixture, count=5)
    fault_id = "HeatingNoResponse"
    app.fault_evidence.flush()
    assert app.fault_evidence.get(fault_id)["active"]
    # Bypass the component's ordinary checkpoint validation to simulate an
    # unreadable previous runtime while preserving independent fault evidence.
    monitor._store.save({"version": 2, "latches": latches})
    fixture.clock.advance(60, observed=False)

    restarted, _ = start(settings)
    assert restarted.fm.faults[fault_id].evaluation.active
    assert (
        restarted.fm.faults[fault_id].evaluation.status
        is FaultEvaluationStatus.UNEVALUABLE
    )
    assert restarted.mqtt_entities.get_attributes(f"sensor.fault_{fault_id}")[
        "retained_hazard_unknown"
    ]
