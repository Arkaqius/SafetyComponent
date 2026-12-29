"""Validate the heating owner ledger independently of component configuration."""

import json
from uuid import UUID

import pytest
from pydantic import ValidationError

from components.core.sqlite_state_store import SqliteStateDatabase, SqliteStateStore
from components.safetycomponents.heating.assertion_store import (
    MAX_ASSERTIONS,
    MAX_CHECKPOINT_BYTES,
    HeatingAssertion,
    HeatingAssertionCheckpoint,
    HeatingAssertionStore,
    HeatingRuntimeStore,
    load_heating_assertions,
)
from components.safetycomponents.heating.state import fingerprint


def assertion(**changes):
    """Construct an example R04 assertion with stable source and incident identity."""
    return HeatingAssertion.model_validate(
        {
            "symptom_id": "Heating_no_response_Main",
            "fault_id": "HeatingNoResponse",
            "rule": "R04",
            "installation": "Main",
            "incident_id": str(UUID(int=1)),
            "binding_fingerprint": "a" * 64,
            "status": "current",
            "onset_utc": 103.0,
            "elapsed_seconds": 15.0,
            **changes,
        }
    )


@pytest.mark.parametrize(
    "changes",
    [
        {"fault_id": "HeatingExcessTemperature"},
        {"symptom_id": "Heating_no_response_Other"},
        {"incident_id": "not-an-incident"},
        {"elapsed_seconds": float("inf")},
        {"elapsed_seconds": -1},
        {"room": "Study"},
        {"binding_fingerprint": None},
        {"raw_config": {"unexpected": True}},
        {"status": "unknown"},
    ],
)
def test_assertion_rejects_untrusted_identity_and_evidence(changes):
    with pytest.raises(ValidationError):
        assertion(**changes)


def test_only_trusted_rule_selects_fault_level():
    maintenance = assertion(
        rule="R13", symptom_id="Heating_maintenance_Main", fault_id="HeatingMaintenance"
    )
    assert maintenance.level == 4
    assert assertion().level == 3


def test_checkpoint_checks_schema_and_record_identity():
    record = assertion(status="retained")
    assert (
        HeatingAssertionCheckpoint(generation=1, records={record.key: record}).records[
            record.key
        ]
        == record
    )
    for fields in (
        {"schema_version": True, "generation": 1},
        {"schema_version": 0, "generation": 1},
        {"generation": 1, "unexpected": True},
        {"generation": 1, "records": {"other": record}},
    ):
        with pytest.raises(ValidationError):
            HeatingAssertionCheckpoint.model_validate(fields)


def test_checkpoint_count_boundary():
    records = {}
    for index in range(MAX_ASSERTIONS + 1):
        record = assertion(incident_id=str(UUID(int=index + 1)))
        records[record.key] = record
    with pytest.raises(ValidationError):
        HeatingAssertionCheckpoint(generation=1, records=records)
    records.pop(record.key)
    assert (
        len(HeatingAssertionCheckpoint(generation=1, records=records).records)
        == MAX_ASSERTIONS
    )


def test_atomic_checkpoint_and_exact_byte_bound(tmp_path, monkeypatch):
    store = HeatingAssertionStore(SqliteStateDatabase(tmp_path / "heating.sqlite3"))
    record = assertion(status="retained")
    checkpoint = HeatingAssertionCheckpoint(generation=1, records={record.key: record})
    assert store.load() is None
    store.save(checkpoint)
    assert store.load() == checkpoint

    # Apply the same UTF-8 comparison at the exact encoded size and one byte below.
    from components.safetycomponents.heating import assertion_store

    assert MAX_CHECKPOINT_BYTES == 1_048_576
    payload = checkpoint.encode()
    monkeypatch.setattr(
        assertion_store, "MAX_CHECKPOINT_BYTES", len(payload.encode("utf-8"))
    )
    assert checkpoint.encode() == payload
    monkeypatch.setattr(
        assertion_store, "MAX_CHECKPOINT_BYTES", len(payload.encode("utf-8")) - 1
    )
    with pytest.raises(ValueError, match="byte"):
        store.save(checkpoint)
    monkeypatch.setattr(assertion_store, "MAX_CHECKPOINT_BYTES", MAX_CHECKPOINT_BYTES)
    assert store.load() == checkpoint


def runtime_with_assertion(original):
    contract = {
        "systems": {"Main": {"profile": "Fixture", "rooms": {}}},
        "profiles": {"Fixture": {"enabled_rules": ["R01", "R04"]}},
    }
    return {
        "version": 2,
        "contract": contract,
        "fingerprint": fingerprint(contract),
        "engines": {"Main": {"episodes": {}}},
        "latches": {
            original.symptom_id: {"active": True},
            "Heating_supervision_loss_Main": {"active": False},
        },
        "incidents": {original.fault_id: original.incident_id},
        "incident_owners": {original.fault_id: original.symptom_id},
    }


def test_committed_empty_ledger_prevents_legacy_checkpoint_resurrection(tmp_path):
    database = SqliteStateDatabase(tmp_path / "heating.sqlite3")
    legacy_path = tmp_path / "legacy.json"
    assert load_heating_assertions(database, legacy_path) is None
    original = assertion()
    snapshot = runtime_with_assertion(original)
    database.store("heating_monitor_state", legacy_path).save(snapshot)
    loaded = load_heating_assertions(database, legacy_path)
    assert loaded is not None
    record = next(iter(loaded.records.values()))
    assert record.incident_id == original.incident_id
    assert record.status == "retained"
    assert record.binding_fingerprint == snapshot["fingerprint"]
    assert record.elapsed_seconds is None

    cleared = HeatingAssertionCheckpoint(generation=1)
    HeatingAssertionStore(database).save(cleared)
    assert load_heating_assertions(database, legacy_path) == cleared


def test_committed_clear_during_v2_import_wins_with_monitor_disabled(tmp_path, monkeypatch):
    database = SqliteStateDatabase(tmp_path / "heating.sqlite3")
    legacy_path = tmp_path / "legacy.json"
    legacy_path.write_text(json.dumps(runtime_with_assertion(assertion())), encoding="utf-8")
    cleared = HeatingAssertionCheckpoint(generation=1)
    original_load = SqliteStateStore.load

    def commit_clear_during_import(store):
        snapshot = original_load(store)
        if store.name == "heating_monitor_state":
            HeatingAssertionStore(database).save(cleared)
        return snapshot

    monkeypatch.setattr(SqliteStateStore, "load", commit_clear_during_import)
    assert load_heating_assertions(database, legacy_path) == cleared


def test_linked_v2_restart_is_idempotent(tmp_path):
    database = SqliteStateDatabase(tmp_path / "heating.sqlite3")
    storage = database.store("heating_monitor_state", tmp_path / "legacy.json")
    snapshot = runtime_with_assertion(assertion())
    storage.save(snapshot)
    owner = HeatingRuntimeStore(storage)
    assert owner.load_runtime() == (True, snapshot)
    owner.select_current(owner.bindable_keys)
    owner.save(snapshot)

    restarted = HeatingRuntimeStore(storage)
    stored = {**snapshot, "ledger_generation": 1}
    assert restarted.load_runtime() == (True, stored)
    first = restarted.assertions
    assert first is not None
    assert restarted.load_runtime() == (True, stored)
    assert restarted.assertions == first
    assert first.generation == 1
    assert {row.incident_id for row in first.records.values()} == {str(UUID(int=1))}


def test_linked_checkpoint_rolls_back_both_namespaces_when_either_write_fails(
    tmp_path, monkeypatch
):
    database = SqliteStateDatabase(tmp_path / "heating.sqlite3")
    runtime = database.store("heating_monitor_state", tmp_path / "legacy.json")
    ledger = HeatingAssertionStore(database).storage
    runtime.save_linked(
        {"ledger_generation": 1}, ledger, {"generation": 1}, expected_generation=None
    )

    def fail_write(_connection, _sections):
        raise ValueError("fixture failure after runtime replacement")

    monkeypatch.setattr(ledger, "_write", fail_write)
    with pytest.raises(ValueError, match="fixture failure"):
        runtime.save_linked(
            {"ledger_generation": 2}, ledger, {"generation": 2}, expected_generation=1
        )
    assert runtime.load_linked(ledger) == ({"ledger_generation": 1}, {"generation": 1})


def test_linked_checkpoint_refuses_to_replace_newer_generation(tmp_path):
    database = SqliteStateDatabase(tmp_path / "heating.sqlite3")
    runtime = database.store("heating_monitor_state", tmp_path / "legacy.json")
    ledger = HeatingAssertionStore(database).storage
    runtime.save_linked(
        {"ledger_generation": 1}, ledger, {"generation": 1}, expected_generation=None
    )
    runtime.save_linked(
        {"ledger_generation": 2}, ledger, {"generation": 2}, expected_generation=1
    )

    with pytest.raises(ValueError, match="generation changed"):
        runtime.save_linked(
            {"ledger_generation": 2, "stale": True},
            ledger,
            {"generation": 2},
            expected_generation=1,
        )
    assert runtime.load_linked(ledger) == ({"ledger_generation": 2}, {"generation": 2})
