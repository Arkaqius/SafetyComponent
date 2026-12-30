"""Exercise source, heating-loss and equipment timing allocations."""

import pytest
import yaml

from build_app_config import (
    CONFIG_DIR,
    SYSTEM_CONFIG_PATH,
    compile_config,
    load_mapping,
)
from components.core.snapshot_writer import SnapshotWriter
from components.safetycomponents.heating.assertion_store import HeatingCheckpointWriter
from components.safetycomponents.heating.rules import HeatingRuleEngine
from components.safetycomponents.heating.schema import HeatingConfig
from test_heating_additional_rules import configuration as thermal_configuration
from test_heating_additional_rules import data as thermal_data
from test_heating_monitor import build_component
from test_heating_persistence_lifecycle import ControlledHeatingExecutor
from test_heating_rules import config, evaluate, profile, tick


@pytest.mark.parametrize("maximum_age", [10, 14, 15])
def test_source_supervision_reserves_both_reconciliations(tmp_path, maximum_age):
    selected = config(tmp_path, "R04")
    selected["systems"]["Main"]["inputs"]["flow_temperature"]["max_age_seconds"] = (
        maximum_age
    )
    expected_total = maximum_age + 5 + 2 * 5 + 1 + 30
    if expected_total <= 60:
        HeatingConfig.model_validate(selected)
    else:
        with pytest.raises(ValueError, match="60-second source budget"):
            HeatingConfig.model_validate(selected)


def test_checkpoint_acknowledgement_budget_expires_at_the_confirmation_tick():
    executor = ControlledHeatingExecutor()
    writer = HeatingCheckpointWriter(SnapshotWriter(executor), lambda snapshot: None)
    receipts = {"heating": ("incident", "attempt")}
    writer.submit({"version": 1}, receipts, now=100)

    writer.observe(now=104.999, allowance=5)
    assert writer.error is None
    assert not writer.acknowledges("heating", receipts["heating"])

    writer.observe(now=105, allowance=5)
    assert writer.error == "checkpoint_ack_timeout"
    assert not writer.acknowledges("heating", receipts["heating"])

    executor.finish()
    writer.observe(now=110, allowance=5)
    assert writer.error is None
    assert writer.acknowledges("heating", receipts["heating"])


@pytest.mark.parametrize("allowance", [1744, 1745])
def test_unresolved_heating_loss_admission_accounts_for_supervision(
    tmp_path, allowance
):
    selected = config(tmp_path, "R03")
    profile_config = selected["profiles"]["Commissioned"]
    profile_config["missing_demand"].update(
        maximum_unresolved_seconds=1800,
        request_allowance_seconds=allowance,
        failure_seconds=0,
    )
    if allowance == 1744:
        HeatingConfig.model_validate(selected)
    else:
        with pytest.raises(ValueError, match="complete timing allocation"):
            HeatingConfig.model_validate(selected)


@pytest.mark.parametrize("notification", [34, 35])
def test_admission_uses_configured_l3_acceptance_bound(tmp_path, notification):
    selected = config(tmp_path, "R04")
    selected["notification_acceptance_seconds"] = notification
    if notification == 34:
        HeatingConfig.model_validate(selected)
    else:
        with pytest.raises(ValueError, match="60-second source budget"):
            HeatingConfig.model_validate(selected)


def test_compiler_passes_distinct_l2_and_l3_notification_deadlines(tmp_path):
    system = load_mapping(SYSTEM_CONFIG_PATH)
    deadlines = system["runtime_cfg"]["notification"]["retry"]["deadlines_seconds"]
    deadlines.update({2: 30, 3: 34})
    user = load_mapping(CONFIG_DIR / "user_config.example.yml")
    user["user_config"]["components_enabled"]["HeatingSystemMonitorComponent"] = True
    system_path = tmp_path / "system.yml"
    user_path = tmp_path / "user.yml"
    system_path.write_text(yaml.safe_dump(system), encoding="utf-8")
    user_path.write_text(yaml.safe_dump(user), encoding="utf-8")

    compiled = compile_config(
        system_path,
        user_path,
        home_assistant_config={"latitude": 50.0, "longitude": 20.0},
    )["SafetyFunctions"]["user_config"]["safety_components"]
    heating = compiled["HeatingSystemMonitorComponent"]
    assert heating["notification_acceptance_seconds"] == 34
    assert heating["thermal_notification_acceptance_seconds"] == 30


def test_qualification_starts_early_enough_for_configured_acceptance():
    engine = HeatingRuleEngine(profile("R03"), 5, 2, notification_acceptance_seconds=34)
    evaluate(engine, "R03")
    before = evaluate(engine, "R03", 159, target_temperature=17)
    assert before.violation is None and before.quality_cause is None
    result = evaluate(engine, "R03", 160, target_temperature=17)
    assert result.violation is None and result.quality_cause == "target_changed"
    assert result.remaining_seconds == 60


@pytest.mark.parametrize(
    "rule,policy_field,symptom",
    [
        ("R10", "mode_temperature", "Heating_mode_overtemperature_Main"),
        ("R11", "absolute_temperature", "Heating_absolute_overtemperature_Main"),
    ],
)
def test_thermal_allocation_admits_hot_flow_and_checks_l2_deadline(
    tmp_path, rule, policy_field, symptom
):
    selected = thermal_configuration(tmp_path, rule)
    allocation = selected["profiles"]["Commissioned"][policy_field]["allocation"]
    allocation["allocation_key"] = "Generic"
    with pytest.raises(ValueError, match="HSM-H05"):
        HeatingConfig.model_validate(selected)

    allocation["allocation_key"] = "HSM-H05/Fixture"
    selected["thermal_notification_acceptance_seconds"] = 31
    with pytest.raises(ValueError, match="thermal notification"):
        HeatingConfig.model_validate(selected)

    selected["thermal_notification_acceptance_seconds"] = 30
    readings = thermal_data()
    readings["sensor.flow_temperature"]["state"] = "95"
    monitor, _, _, clock = build_component(tmp_path, readings, configuration=selected)
    monitor._tick()
    tick(monitor, clock, readings)
    assert monitor._latches[symptom].active
