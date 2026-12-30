"""Exercise the applied heating projection and its bounded evidence."""

import json
from pathlib import Path

import pytest

from components.safetycomponents.heating.heating_system_monitor_component import (
    MAX_DIAGNOSTIC_BYTES,
    HeatingSystemMonitorComponent,
)
from test_heating_monitor import binding, build_component


def test_available_diagnostic_sources_can_be_healthy_with_partial_coverage(tmp_path):
    contract_path = Path(__file__).parent / "fixtures/heating/qualification_contract.json"
    contract = json.loads(contract_path.read_text(encoding="utf-8"))
    expected = next(case for case in contract["cases"] if case["id"] == "diagnostic_only")
    readings = {
        "sensor.health": {"state": "ok", "attributes": {}},
        "sensor.flow": {"state": "35", "attributes": {}},
    }
    monitor, _, _, _ = build_component(tmp_path, readings)
    monitor._tick()
    entity_id = "sensor.heating_system_main"
    attributes = monitor.mqtt_entities.get_attributes(entity_id)
    assert attributes["schema_version"] == contract["diagnostic_schema_version"]
    assert monitor.mqtt_entities.entity_states[entity_id] == "healthy"
    assert attributes["coverage"] == expected["coverage"]
    assert attributes["phase"] == "unknown"
    assert attributes["runtime_id"] == monitor._runtime_id
    assert len(attributes["rules"]) == 13
    supervision = next(rule for rule in attributes["rules"] if rule["key"] == "R01")
    assert supervision["status"] == expected["rule_status"]
    assert supervision["active"] is expected["active"]
    assert supervision["contributors_total"] == expected["total"]
    assert supervision["contributors_omitted"] == expected["omitted"]
    assert all(
        row["age_seconds"] == expected["observed_age_seconds"] for row in attributes["inputs"]
    )


@pytest.mark.parametrize("input_count", [64, 65])
def test_heating_diagnostics_count_and_bound_room_inputs(tmp_path, input_count):
    readings = {"sensor.flow": {"state": "35", "attributes": {}}}
    rooms: dict[str, dict] = {}
    roles = ("room_temperature", "target_temperature", "heating_permitted")
    for index in range(input_count - 1):
        room_key = f"Room{index // len(roles):02}"
        room = rooms.setdefault(room_key, {"friendly_name": room_key, "inputs": {}})
        role = roles[index % len(roles)]
        entity_id = f"sensor.heating_fixture_{index}"
        sample = binding(entity_id).model_dump()
        if role == "heating_permitted":
            sample["evidence_kind"] = "intent"
        room["inputs"][role] = sample
        readings[entity_id] = {
            "state": "on" if role == "heating_permitted" else "20",
            "attributes": {},
        }
    configuration = {
        "systems": {
            "Main": {
                "friendly_name": "Fixture",
                "inputs": {"flow_temperature": binding("sensor.flow", unit="°C").model_dump()},
                "rooms": rooms,
            },
        },
    }
    monitor, _, _, _ = build_component(tmp_path, readings, configuration=configuration)
    monitor._tick()
    current = monitor.mqtt_entities.get_attributes("sensor.heating_system_main")
    assert len(current["inputs"]) == 64
    assert current["inputs_total"] == input_count
    assert current["inputs_omitted"] == input_count - 64


def test_oversized_heating_projection_retains_active_summary_and_detail():
    rows = [
        {"symptom_id": f"Heating_fixture_{index}", "active": index == 0, "room": "ż" * 1000}
        for index in range(32)
    ]
    rules = [
        {
            "key": f"R{index:02}",
            "active": True,
            "contributors": list(rows),
            "contributors_total": 33,
            "contributors_omitted": 1,
            "reasons": ["Fixture reason"],
        }
        for index in range(1, 14)
    ]
    attributes = {"rules": rules, "inputs": [], "inputs_total": 0, "inputs_omitted": 0}
    HeatingSystemMonitorComponent._bound_diagnostics(attributes)
    assert len(json.dumps(attributes, ensure_ascii=False).encode("utf-8")) <= MAX_DIAGNOSTIC_BYTES
    assert len(rules) == 13
    assert all(
        rule["active"] and rule["contributors"] == rows[:1] and rule["contributors_omitted"] == 32
        for rule in rules
    )
