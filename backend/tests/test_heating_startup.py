"""Startup acceptance for unresolved heating incidents and read-only recovery."""

import json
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
from components.core.types_common import FaultState, RecoveryActionState
from components.safetycomponents.heating.assertion_store import (
    HeatingAssertionCheckpoint,
    HeatingAssertionStore,
)
from components.safetycomponents.heating.heating_system_monitor_component import (
    HeatingSystemMonitorComponent,
)
from heating_support import (
    HeatingPublications,
    ImmediateHeatingExecutor,
    fictional_heating,
    reviewed_heating_configuration,
)
from SafetyFunctions import SafetyFunctions
from test_heating_additional_rules import profile as distribution_profile
from test_heating_assertions import assertion

from .fixtures.hass_fixture import drain_responses, install_response_fakes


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

    def start(args, *, commissioned=True):
        capture = HeatingPublications()
        runtime = deepcopy(args)
        component = runtime["user_config"]["safety_components"]
        if commissioned:
            component["HeatingSystemMonitorComponent"] = reviewed_heating_configuration(
                component["HeatingSystemMonitorComponent"]
            )
        app = SafetyFunctions(args=runtime)
        app.run_in = lambda callback, delay, **kwargs: (callback, delay, kwargs)
        app.get_state = fixture.read
        app.render_template = lambda *_args, **_kwargs: "Fixture"
        app.call_service = capture.service
        app.log = Mock()
        install_response_fakes(app, app, capture_only=True)
        app._snapshot_writers["heating_monitor_state"] = SnapshotWriter(
            ImmediateHeatingExecutor()
        )
        app.initialize()
        drain_responses(app)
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
    fault_topic = restored.mqtt_entities.attributes_topic(f"sensor.fault_{fault_id}")
    first_attributes = next(
        json.loads(details["payload"])
        for kind, details in publications.records
        if kind == "mqtt/publish" and details.get("topic") == fault_topic
    )
    assert first_attributes["active"] is True
    assert first_attributes["runtime_id"] == restored.runtime_id != app.runtime_id
    assert any(
        item["incident_id"] == original
        for item in first_attributes["retained_assertions"]
    )
    coverage = restored.mqtt_entities.get_attributes("sensor.safety_coverage_state")
    assert coverage["runtime_id"] == restored.runtime_id
    assert any(
        item["incident_id"] == original
        for item in coverage["retained_heating_assertions"]
    )
    system_topic = restored.mqtt_entities.state_topic("sensor.safetysystem_state")
    first_system_state = next(
        details["payload"]
        for kind, details in publications.records
        if kind == "mqtt/publish" and details.get("topic") == system_topic
    )
    assert first_system_state in {"hazard", "warning", "emergency"}
    assert restored.mqtt_entities.get_attributes("sensor.safetysystem_state")[
        "runtime_id"
    ] == restored.runtime_id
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


def test_two_rooms_follow_need_request_response_and_delivery_to_recovery(heating_app):
    fixture, settings, start = heating_app
    user = settings["user_config"]
    user["notification"]["mobile"]["services"] = ["notify/fixture"]
    heating = user["safety_components"]["HeatingSystemMonitorComponent"]
    profile = heating["profiles"]["Fixture"]
    profile["enabled_rules"].append("R09")
    profile["room_delivery"] = distribution_profile("R09").room_delivery.model_dump()
    system = heating["systems"]["Main"]
    study = system["rooms"]["Study"]["inputs"]

    def bind(role, raw, template):
        source = f"sensor.fixture_{role}"
        fixture.samples[source] = {"state": raw, "attributes": {"sample_at": 100}}
        return {**template, "entity_id": source}

    binary = {**system["inputs"]["boiler_active"], "evidence_kind": "measurement"}
    system["inputs"]["pump_active"] = bind("pump_active", "off", binary)
    study["heat_delivery_active"] = bind("study_delivery", "on", binary)
    study["room_inhibited"] = bind(
        "study_inhibited", "off", {**binary, "evidence_kind": "intent"}
    )
    office = deepcopy(study)
    office["room_temperature"] = bind("office_temperature", "18", study["room_temperature"])
    office["heat_delivery_active"] = bind("office_delivery", "on", binary)
    office["room_inhibited"] = bind(
        "office_inhibited", "off", {**binary, "evidence_kind": "intent"}
    )
    system["rooms"]["Office"] = {"friendly_name": "Office", "inputs": office}

    def set_input(binding, value):
        fixture.samples[binding["entity_id"]]["state"] = value

    set_input(system["inputs"]["device_status"], "ready")
    set_input(system["inputs"]["heat_request"], "off")
    app, publications = start(settings)
    monitor = sample_heating(app, fixture, count=4)
    drain_responses(app)
    demand = app.fm.faults["HeatingMissingDemand"].evaluation
    response = app.fm.faults["HeatingNoResponse"].evaluation
    delivery = app.fm.faults["HeatingRoomDeliveryInsufficient"].evaluation
    assert demand.active_contributors == {
        "Heating_missing_demand_Main_Office", "Heating_missing_demand_Main_Study",
    }
    assert not response.active and not delivery.active

    set_input(system["inputs"]["heat_request"], "on")
    sample_heating(app, fixture, count=4)
    drain_responses(app)
    assert not demand.active
    assert response.active and not delivery.active
    assert monitor._evidence["Heating_no_response_Main"]["need_budget"]["elapsed_seconds"] < 120

    set_input(system["inputs"]["boiler_active"], "on")
    set_input(system["inputs"]["pump_active"], "on")
    set_input(system["inputs"]["flow_temperature"], "45")
    for step in range(8):
        temperature = str(18 - step * 0.2)
        set_input(study["room_temperature"], temperature)
        set_input(office["room_temperature"], temperature)
        sample_heating(app, fixture)
    drain_responses(app)
    study_id = "Heating_room_delivery_Main_Study"
    office_id = "Heating_room_delivery_Main_Office"
    assert not response.active
    assert delivery.active_contributors == {study_id, office_id}
    incident = monitor._incidents["HeatingRoomDeliveryInsufficient"]
    assert monitor._evidence[office_id]["need_budget"]["reference_target"] == 21
    proposals = [
        item for key, item in app.reco_man._proposals.items() if key in {office_id, study_id}
    ]
    assert proposals and all(
        row["execution_policy"] == "manual" and not row["actuator_entity_id"]
        for row in proposals
    )
    assert any(
        row.get("heating_incident_id") == incident
        and row["result"] == "accepted_by_home_assistant"
        for row in app.notify_man.notification_history
    )

    set_input(study["room_temperature"], "21")
    for step in range(4):
        set_input(office["room_temperature"], str(16.4 - step * 0.2))
        sample_heating(app, fixture)
    assert delivery.active_contributors == {office_id}
    assert monitor._incidents["HeatingRoomDeliveryInsufficient"] == incident

    set_input(office["room_temperature"], "21")
    sample_heating(app, fixture, count=4)
    drain_responses(app)
    assert not delivery.active
    assert not {study_id, office_id}.intersection(app.reco_man._proposals)
    attempts = [
        row for row in app.notify_man.notification_history
        if row.get("heating_incident_id") == incident
    ]
    assert any(
        row.get("heating_incident_id") == incident
        and row["fault_state"] == "CLEARED"
        and row["result"] == "accepted_by_home_assistant"
        and "Office" in row["message"]
        and "21 °C" in row["message"]
        for row in attempts
    ), [(row["fault_state"], row["result"], row["message"]) for row in attempts]
    assert all(
        kind in {"mqtt/publish", "notify/fixture", "symptom"}
        for kind, _ in publications.records
    )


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
    coverage = restarted.mqtt_entities.get_attributes("sensor.safety_coverage_state")
    assert all(
        row["fault_id"] != fault_id
        for row in coverage.get("retained_heating_assertions", [])
    )


@pytest.mark.parametrize("latches", ["invalid", {}])
@pytest.mark.parametrize("monitoring_enabled", [True, False])
def test_missing_or_corrupt_latches_keep_active_journal_witness(
    heating_app, latches, monitoring_enabled
):
    fixture, settings, start = heating_app
    app, _ = start(settings)
    monitor = sample_heating(app, fixture, count=5)
    fault_id = "HeatingNoResponse"
    app.fault_evidence.flush()
    assert app.fault_evidence.get(fault_id)["active"]
    # Bypass the component's ordinary checkpoint validation to simulate an
    # unreadable previous runtime while preserving independent fault evidence.
    monitor._store.save({"version": 2, "latches": latches})
    HeatingAssertionStore(app.state_database).storage.save({"schema_version": 0})
    fixture.clock.advance(60, observed=False)
    if not monitoring_enabled:
        enabled = settings["user_config"]["components_enabled"]
        enabled["HeatingSystemMonitorComponent"] = False
        enabled["EntityMonitorComponent"] = True

    restarted, _ = start(settings)
    assert restarted.fm.faults[fault_id].evaluation.active
    assert (
        restarted.fm.faults[fault_id].evaluation.status
        is FaultEvaluationStatus.UNEVALUABLE
    )
    assert restarted.mqtt_entities.get_attributes(f"sensor.fault_{fault_id}")[
        "retained_hazard_unknown"
    ]
    coverage = restarted.mqtt_entities.get_attributes("sensor.safety_coverage_state")
    assert coverage["retained_heating_unknown"] is True
    assert coverage["retained_heating_assertion_count"] == 0
    assert "retained_external_assertion_count" not in coverage


@pytest.mark.parametrize("retained_count", [32, 33])
def test_global_projection_bounds_retained_details_without_losing_danger(
    heating_app, retained_count
):
    _, settings, start = heating_app
    app, _ = start(settings)
    records = [
        assertion(
            installation=f"Previous{index}",
            symptom_id=f"Heating_no_response_Previous{index}",
            status="retained",
        )
        for index in range(retained_count)
    ]
    app._heating_assertions = {record.key: record for record in records}
    app.fm.restore_heating_assertions(
        app._heating_assertions, current_keys=set(), uncertain_faults=set()
    )
    coverage = app._external_coverage_snapshot()
    assert coverage["state"] == "UNKNOWN"
    assert app.fm.faults["HeatingNoResponse"].evaluation.active
    assert coverage["retained_heating_assertion_count"] == retained_count
    assert len(coverage["retained_heating_assertions"]) == 32
    assert coverage["retained_heating_assertions_omitted"] == retained_count - 32
    assert all(
        item["fault_id"] == "HeatingNoResponse"
        for item in coverage["retained_heating_assertions"]
    )


def test_authoritative_empty_ledger_prevents_restoring_older_active_latch(heating_app):
    fixture, settings, start = heating_app
    app, _ = start(settings)
    monitor = sample_heating(app, fixture, count=5)
    symptom_id = "Heating_no_response_Main"
    old = monitor._store.load()
    assert old["latches"][symptom_id]["active"]
    assert (
        HeatingAssertionStore(app.state_database).load().generation
        == old["ledger_generation"]
    )

    HeatingAssertionStore(app.state_database).save(
        HeatingAssertionCheckpoint(generation=old["ledger_generation"] + 1)
    )
    restarted, _ = start(settings)
    assert not restarted.fm.faults["HeatingNoResponse"].evaluation.active
    assert not restarted.mqtt_entities.get_attributes("sensor.safety_coverage_state").get(
        "retained_heating_unknown"
    )
    assert (
        not restarted.sm_modules["HeatingSystemMonitorComponent"]
        ._latches[symptom_id]
        .active
    )


def test_invalid_runtime_keeps_ledger_alarm_and_requalifies_current_latch(heating_app):
    fixture, settings, start = heating_app
    app, _ = start(settings)
    monitor = sample_heating(app, fixture, count=5)
    fault_id = "HeatingDeviceFault"
    symptom_id = "Heating_device_fault_Main"
    snapshot = monitor._store.load()
    original = snapshot["incidents"][fault_id]
    snapshot["quality_pending"] = None
    monitor._store.save(snapshot)

    restarted, publications = start(settings)
    monitor = restarted.sm_modules["HeatingSystemMonitorComponent"]
    assert monitor._restore_error == "invalid heating cause qualification"
    assert not monitor._latches[symptom_id].active
    assert restarted.fm.faults[fault_id].evaluation.active
    assert any(
        row["incident_id"] == original
        for row in restarted.fm.retained_assertions(fault_id)
    )

    sample_heating(restarted, fixture)
    assert not monitor._latches[symptom_id].active
    sample_heating(restarted, fixture)
    assert monitor._latches[symptom_id].active
    assert any(
        kind == "symptom"
        and fields["symptom_id"] == symptom_id
        and fields["state"] == FaultState.SET
        and fields["additional_info"]["incident_id"] != original
        for kind, fields in publications.records
    )


def test_missing_review_after_restart_retains_original_alarm(heating_app):
    fixture, settings, start = heating_app
    app, _ = start(settings)
    monitor = sample_heating(app, fixture, count=5)
    fault_id = "HeatingNoResponse"
    original = monitor._incidents[fault_id]
    restored, _ = start(settings, commissioned=False)
    diagnostic_monitor = restored.sm_modules["HeatingSystemMonitorComponent"]
    assert set(diagnostic_monitor._latches) == {"Heating_supervision_loss_Main"}
    assert restored.fm.faults[fault_id].evaluation.active
    assert any(row["incident_id"] == original for row in restored.fm.retained_assertions(fault_id))

    fixture.samples["sensor.gateway_boiler_active"]["state"] = "on"
    sample_heating(restored, fixture, count=5)
    assert restored.fm.faults[fault_id].evaluation.active


@pytest.mark.parametrize("monitoring_enabled", [True, False])
def test_restart_requires_fresh_evidence_for_heating_recovery(
    heating_app, monitoring_enabled
):
    fixture, settings, start = heating_app
    settings["user_config"]["recovery"]["persistence"]["enabled"] = True
    app, _ = start(settings)
    sample_heating(app, fixture, count=5)
    symptom_id = "Heating_no_response_Main"
    assert app.fm.faults["HeatingNoResponse"].evaluation.active
    app.reco_man.state_store.save(
        {
            "version": 1,
            "proposals": [
                {
                    "proposal_id": symptom_id,
                    "status": RecoveryActionState.AWAITING_CONFIRMATION.name,
                    "execution_policy": "user_confirmed",
                    "confirmation_token": "fixture",
                }
            ],
            "command_failures": [
                {
                    "symptom_id": symptom_id,
                    "entity_id": "switch.fixture",
                    "detail": "postcondition_timeout",
                    "postconditions": {"binary_sensor.fixture": "off"},
                }
            ],
        }
    )
    if not monitoring_enabled:
        enabled = settings["user_config"]["components_enabled"]
        enabled["HeatingSystemMonitorComponent"] = False
        enabled["EntityMonitorComponent"] = True

    fixture.samples["sensor.gateway_flow_temperature"]["state"] = "unavailable"
    restarted, _ = start(settings)
    assert restarted.fm.faults["HeatingNoResponse"].evaluation.active
    manager = restarted.reco_man
    assert symptom_id not in manager._proposals
    assert manager.failed_recovery_commands() == {}
    assert (symptom_id, "switch.fixture") not in manager._command_failure_handles
    assert (symptom_id, "switch.fixture") not in manager._command_postconditions


def test_replacing_one_installation_keeps_the_other_episode_and_retains_original_danger(
    heating_app,
):
    fixture, settings, start = heating_app
    systems = settings["user_config"]["safety_components"][
        "HeatingSystemMonitorComponent"
    ]["systems"]
    systems["Other"] = deepcopy(systems["Main"])
    systems["Other"]["friendly_name"] = "Other fixture installation"
    app, _ = start(settings)
    before = sample_heating(app, fixture, count=5)
    fault_id = "HeatingNoResponse"
    main = "Heating_no_response_Main"
    other = "Heating_no_response_Other"
    old_onset = before._engines["Main"].episodes[main].onset_utc
    old_incident = before._incidents[fault_id]

    systems["Other"]["inputs"]["flow_temperature"]["entity_id"] = (
        "sensor.replacement_flow"
    )
    restarted, _ = start(settings)
    after = restarted.sm_modules["HeatingSystemMonitorComponent"]
    assert after._latches[main].active
    assert after._engines["Main"].episodes[main].onset_utc == old_onset
    assert not after._latches[other].active
    assert restarted.fm.faults[fault_id].evaluation.active
    assert any(
        row["symptom_id"] == other and row["incident_id"] == old_incident
        for row in restarted.fm.retained_assertions(fault_id)
    )

    sample_heating(restarted, fixture)
    checkpoint = HeatingAssertionStore(restarted.state_database).load()
    assert checkpoint is not None
    assert any(
        record.symptom_id == other
        and record.status == "retained"
        and record.incident_id == old_incident
        for record in checkpoint.records.values()
    )
