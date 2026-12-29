"""Controlled assertions about the shared writer used by the heating owner."""

import pytest

from components.core.snapshot_writer import SnapshotWriter
from components.core.sqlite_state_store import SqliteStateDatabase
from components.core.types_common import FaultState
from heating_support import ControlledHeatingExecutor, FaultingHeatingStore
from test_heating_monitor import build_component
from test_heating_rules import config, states, tick


def test_blocked_assertion_write_keeps_only_the_latest_pending_generation(tmp_path):
    database = SqliteStateDatabase(tmp_path / "state.sqlite3")
    storage = FaultingHeatingStore(
        database.record_store("heating_assertions", max_bytes=1024)
    )
    executor = ControlledHeatingExecutor()
    writer = SnapshotWriter(executor)
    writer.claim("heating")

    assert writer.enqueue(
        "heating", 1, {"incident": "old", "active": True}, storage.save
    )
    assert writer.enqueue(
        "heating", 2, {"incident": "old", "active": False}, storage.save
    )
    assert writer.enqueue(
        "heating", 3, {"incident": "new", "active": True}, storage.save
    )
    assert writer.drain("heating") is None
    assert storage.load() == {}

    executor.finish()
    result = writer.drain("heating")
    assert result is not None and result.revision == 1 and result.error is None
    assert storage.load() == {"incident": "old", "active": True}

    executor.finish()
    result = writer.drain("heating")
    assert result is not None and result.revision == 3 and result.error is None
    assert storage.load() == {"incident": "new", "active": True}


def test_failed_assertion_write_is_reported_without_mutating_the_durable_snapshot(
    tmp_path,
):
    database = SqliteStateDatabase(tmp_path / "state.sqlite3")
    storage = FaultingHeatingStore(
        database.record_store("heating_assertions", max_bytes=1024)
    )
    storage.save({"active": True})
    storage.fail_save = True
    executor = ControlledHeatingExecutor()
    writer = SnapshotWriter(executor)
    writer.claim("heating")

    assert writer.enqueue("heating", 2, {"active": False}, storage.save)
    # Another namespace can complete a normal commit while heating work waits.
    other_store = database.record_store("fixture_other", max_bytes=1024)
    other_store.save({"evaluated": True})
    executor.finish()

    result = writer.drain("heating")
    assert result is not None and result.revision == 2 and result.error == "OSError"
    assert other_store.load() == {"evaluated": True}
    assert storage.load() == {"active": True}


def test_heating_callback_sets_while_checkpoint_worker_is_blocked(tmp_path):
    data = states()
    data["sensor.heat_request"]["state"] = "on"
    monitor, _, events, clock = build_component(
        tmp_path, data, configuration=config(tmp_path, "R04")
    )
    executor = ControlledHeatingExecutor()
    monitor.configure_state_writer(SnapshotWriter(executor))

    monitor._tick()
    assert executor.pending is not None
    for _ in range(5):
        tick(monitor, clock, data)

    assert monitor._save_error == "checkpoint_ack_timeout"
    assert monitor._latches["Heating_no_response_Main"].active
    assert any(
        event["symptom_id"] == "Heating_no_response_Main"
        and event["state"] == FaultState.SET
        for event in events
    )
    assert monitor._store.load() == {}


def test_delayed_clear_cannot_clear_new_failure_or_survive_restart_as_clear(tmp_path):
    data = states()
    data["sensor.heat_request"]["state"] = "on"
    monitor, _, events, clock = build_component(
        tmp_path, data, configuration=config(tmp_path, "R04")
    )
    monitor._tick()
    for _ in range(4):
        tick(monitor, clock, data)
    symptom_id = "Heating_no_response_Main"
    assert monitor._latches[symptom_id].active
    original = monitor._incidents["HeatingNoResponse"]

    executor = ControlledHeatingExecutor()
    monitor.configure_state_writer(SnapshotWriter(executor))
    data["sensor.flow_temperature"]["state"] = "45"
    tick(monitor, clock, data)
    if executor.pending is not None:
        executor.finish()
    tick(monitor, clock, data)
    assert executor.pending is not None
    assert monitor._latches[symptom_id].active

    data["sensor.flow_temperature"]["state"] = "25"
    executor.finish()
    assert monitor._store.load()["latches"][symptom_id]["active"] is True
    restarted, _, _, _ = build_component(
        tmp_path, data, configuration=config(tmp_path, "R04")
    )
    assert restarted._latches[symptom_id].active
    tick(monitor, clock, data)
    assert monitor._latches[symptom_id].active
    assert monitor._incidents["HeatingNoResponse"] == original
    assert not any(
        event["symptom_id"] == symptom_id and event["state"] == FaultState.CLEARED
        for event in events
    )


@pytest.mark.parametrize("fail_write", [False, True])
def test_clear_waits_for_matching_successful_write(tmp_path, fail_write):
    data = states()
    data["sensor.heat_request"]["state"] = "on"
    monitor, _, events, clock = build_component(
        tmp_path, data, configuration=config(tmp_path, "R04")
    )
    monitor._tick()
    for _ in range(4):
        tick(monitor, clock, data)
    symptom_id = "Heating_no_response_Main"
    assert monitor._latches[symptom_id].active

    executor = ControlledHeatingExecutor()
    storage = FaultingHeatingStore(monitor._store)
    monitor._store = storage
    monitor.configure_state_writer(SnapshotWriter(executor))
    data["sensor.flow_temperature"]["state"] = "45"
    tick(monitor, clock, data)
    if executor.pending is not None:
        executor.finish()
    tick(monitor, clock, data)
    assert monitor._latches[symptom_id].active
    assert executor.pending is not None
    storage.fail_save = fail_write
    executor.finish()
    tick(monitor, clock, data)

    clears = [
        event
        for event in events
        if event["symptom_id"] == symptom_id and event["state"] == FaultState.CLEARED
    ]
    assert monitor._latches[symptom_id].active is fail_write
    assert bool(clears) is (not fail_write)
    assert bool(monitor._save_error) is fail_write
    assert storage.load()["latches"][symptom_id]["active"] is True
    if not fail_write:
        assert executor.pending is not None
        executor.finish()
        assert storage.load()["latches"][symptom_id]["active"] is False
