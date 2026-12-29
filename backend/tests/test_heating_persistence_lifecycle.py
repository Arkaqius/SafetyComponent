"""Controlled assertions about the shared writer used by the heating owner."""

from components.core.snapshot_writer import SnapshotWriter
from components.core.sqlite_state_store import SqliteStateDatabase
from heating_support import ControlledHeatingExecutor, FaultingHeatingStore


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
