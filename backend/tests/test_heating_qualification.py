"""Saved-source qualification is bounded and distinct from applied monitoring."""

import json
from copy import deepcopy

import pytest
from pydantic import ValidationError

from components.safetycomponents.heating.heating_system_monitor_component import (
    HeatingSystemMonitorComponent,
)
from components.safetycomponents.heating.qualification import (
    saved_heating_qualification,
)
from components.safetycomponents.heating.schema import HeatingConfig, HeatingQualification, required_inputs
from test_heating_monitor import build_component
from test_heating_rules import config, states, tick


def test_saved_source_qualification_binds_to_exact_policy_and_sources(tmp_path):
    raw = config(tmp_path, "R04")
    parsed = HeatingConfig.model_validate(raw)
    profile = parsed.profiles["Commissioned"]
    system = raw["systems"]["Main"]
    calibration = {key: value for key, value in raw.items() if key != "systems"}
    before = saved_heating_qualification(calibration, raw["systems"], enabled=True)
    assert before["source"] == "saved"
    assert before["systems"]["Main"]["status"] == "evidence_missing"

    roles = required_inputs("R04", profile.no_response)
    system["qualification"] = {
        "schema_version": 1,
        "equipment_ref": "Fixture device manual",
        "policy_fingerprint": profile.policy_fingerprint(),
        "reviewed_at": "2026-01-30T12:00:00Z",
        "bindings": {
            role: {
                "producer_ref": "Fixture producer contract",
                "meaning": role,
                "cadence_bound_seconds": 5,
                "independence_basis": "Fixture topology",
            }
            for role in roles
        },
    }
    assert HeatingConfig.model_validate(raw).systems["Main"].qualification
    assert (
        saved_heating_qualification(calibration, raw["systems"], enabled=True)[
            "systems"
        ]["Main"]["status"]
        == "evidence_reviewed"
    )
    raw["profiles"]["Commissioned"]["no_response"]["startup_allowance_seconds"] += 1
    with pytest.raises(ValidationError, match="fingerprint"):
        HeatingConfig.model_validate(raw)


def test_missing_review_keeps_live_system_diagnostic_only(tmp_path):
    raw = config(tmp_path, "R04")
    readings = states()
    readings["sensor.heat_request"]["state"] = "on"
    monitor, _, events, clock = build_component(
        tmp_path, readings, configuration=raw, commissioned=False
    )
    monitor._tick()
    for _ in range(25):
        tick(monitor, clock, readings)
    assert set(monitor._latches) == {"Heating_supervision_loss_Main"}
    assert not any(event["symptom_id"] == "Heating_no_response_Main" for event in events)
    attributes = monitor.mqtt_entities.get_attributes("sensor.heating_system_main")
    response = next(row for row in attributes["rules"] if row["key"] == "R04")
    assert response["admission"] == "evidence_missing"
    assert attributes["coverage_paths"]["response"] == "evidence_missing"
    assert attributes["coverage"] == "partial"


def qualification_record():
    return {
        "schema_version": 1,
        "equipment_ref": "x" * 512,
        "policy_fingerprint": "a" * 64,
        "reviewed_at": "2026-01-30T12:00:00Z",
        "bindings": {
            f"rooms.Room{index}.room_temperature": {
                "producer_ref": "Fixture producer",
                "meaning": "Temperature",
                "cadence_bound_seconds": 5,
                "independence_basis": "Fixture circuit",
            }
            for index in range(192)
        },
    }


def test_qualification_has_independent_record_text_and_utf8_bounds():
    record = qualification_record()
    HeatingQualification.model_validate(record)
    evidence = next(iter(record["bindings"].values()))
    record["bindings"]["rooms.Room192.room_temperature"] = evidence
    with pytest.raises(ValidationError, match="192"):
        HeatingQualification.model_validate(record)

    record = qualification_record()
    record["equipment_ref"] += "x"
    with pytest.raises(ValidationError, match="512"):
        HeatingQualification.model_validate(record)

    record = qualification_record()
    for evidence in record["bindings"].values():
        evidence["producer_ref"] = "ż" * 512
    with pytest.raises(ValidationError, match="128 KiB"):
        HeatingQualification.model_validate(record)


@pytest.mark.parametrize(
    "field,value",
    [
        ("schema_version", 2),
        ("schema_version", True),
        ("equipment_ref", ""),
        ("policy_fingerprint", "a" * 63),
        ("policy_fingerprint", "A" * 64),
        ("reviewed_at", "2026-01-30T12:00:00"),
        ("reviewed_at", "2026-01-30T12:00:00+01:00"),
        ("bindings", {}),
    ],
)
def test_qualification_rejects_unreviewable_metadata(field, value):
    record = qualification_record()
    record[field] = value
    with pytest.raises(ValidationError):
        HeatingQualification.model_validate(record)


@pytest.mark.parametrize("cadence", [0, -1, float("inf"), float("nan")])
def test_qualification_requires_positive_finite_reviewed_cadence(cadence):
    record = qualification_record()
    next(iter(record["bindings"].values()))["cadence_bound_seconds"] = cadence
    with pytest.raises(ValidationError, match="cadence_bound_seconds"):
        HeatingQualification.model_validate(record)


def test_qualification_utf8_budget_accepts_exact_limit_and_rejects_one_byte_over():
    record = qualification_record()
    record["equipment_ref"] = "ż" + record["equipment_ref"][1:]
    limit = 128 * 1024
    baseline = HeatingQualification.model_validate(record).model_dump_json()
    remaining = limit - len(baseline.encode("utf-8"))
    fields = ("producer_ref", "independence_basis")
    for evidence in record["bindings"].values():
        for field in fields:
            extra = min(remaining, 512 - len(evidence[field]))
            evidence[field] += "x" * extra
            remaining -= extra
        if not remaining:
            break
    assert remaining == 0
    exact = HeatingQualification.model_validate(record).model_dump_json()
    assert len(exact.encode("utf-8")) == limit
    next(iter(record["bindings"].values()))["meaning"] += "x"
    with pytest.raises(ValidationError, match="128 KiB"):
        HeatingQualification.model_validate(record)


@pytest.mark.parametrize("evidence_role", ["missing", "rooms.Other.room_temperature"])
def test_qualification_requires_a_current_matching_role(tmp_path, evidence_role):
    raw = config(tmp_path, "R04")
    record = qualification_record()
    record["bindings"] = {evidence_role: next(iter(record["bindings"].values()))}
    raw["systems"]["Main"]["qualification"] = record
    with pytest.raises(ValidationError, match="unmapped role"):
        HeatingConfig.model_validate(raw)


def test_saved_qualification_caps_systems_rules_and_utf8_metadata(tmp_path):
    raw = config(tmp_path, "R03")
    raw["maximum_systems"] = 16
    system = raw.pop("systems")["Main"]
    sources = {f"Boiler{index:02}": deepcopy(system) for index in range(17)}
    metadata = saved_heating_qualification(raw, sources, enabled=True)
    assert metadata["system_total"] == 17 and metadata["truncated"] is True
    assert len(metadata["systems"]) == 16
    assert all(len(entry["rules"]) == 13 for entry in metadata["systems"].values())

    room = {
        "friendly_name": "Fixture room",
        "inputs": {
            role: system["inputs"][role]
            for role in ("room_temperature", "target_temperature", "heating_permitted")
        },
    }
    for selected in sources.values():
        selected["rooms"] = {
            f"Room{index:02}WithAStableLengthyReference": deepcopy(room)
            for index in range(32)
        }
    bounded = saved_heating_qualification(raw, sources, enabled=True)
    assert 0 < len(bounded["systems"]) < 16
    assert bounded["truncated"] is True
    assert len(json.dumps(bounded, ensure_ascii=False).encode("utf-8")) <= 64 * 1024


def test_group_b_registers_all_heating_sources_and_separate_timestamps(tmp_path):
    raw = config(tmp_path, "R04")
    bindings = raw["systems"]["Main"]["inputs"]
    bindings["flow_temperature"]["observed_at_attribute"] = None
    bindings["flow_temperature"]["observed_at_entity_id"] = "sensor.flow_sample_time"
    bindings["flow_temperature"]["shared_temperature"] = True
    dependencies = HeatingSystemMonitorComponent.get_entity_dependencies(raw)
    expected = {
        binding["entity_id"] for binding in bindings.values()
        if not binding.get("shared_temperature")
    } | {"sensor.flow_sample_time"}
    assert {row["entity_id"] for row in dependencies} == expected
    assert len({row["key"] for row in dependencies}) == len(dependencies)
    assert all(row["owner"] == "HeatingSystemMonitorComponent" for row in dependencies)
    assert all(row["fault_owner"] == "none" for row in dependencies)


@pytest.mark.parametrize(
    "change",
    [
        {"max_age_seconds": 9},
        {"observed_at_attribute": "different_time"},
        {"independence_group": "different_group"},
        {"shared_temperature": True},
    ],
)
def test_repeated_heating_source_requires_compatible_contracts(tmp_path, change):
    raw = config(tmp_path, "R04")
    raw["systems"]["Other"] = deepcopy(raw["systems"]["Main"])
    HeatingConfig.model_validate(raw)
    raw["systems"]["Other"]["inputs"]["flow_temperature"].update(change)
    with pytest.raises(ValidationError, match="conflicting heating source contracts"):
        HeatingConfig.model_validate(raw)


def test_heating_source_allows_distinct_attributes_on_the_same_entity(tmp_path):
    raw = config(tmp_path, "R04")
    raw["systems"]["Other"] = deepcopy(raw["systems"]["Main"])
    raw["systems"]["Other"]["inputs"]["flow_temperature"].update(
        attribute="secondary_flow", max_age_seconds=9
    )
    assert len(HeatingConfig.model_validate(raw).systems) == 2
