"""Bound durable heating assertions independently of configured mechanisms."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Annotated, Any, Callable, Literal, Mapping
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from components.core.snapshot_writer import SnapshotWriter
from components.core.sqlite_state_store import SqliteStateDatabase, SqliteStateStore

from .engine import RULES
from .schema import RuleKey
from .state import contract_latches, fingerprint

NAMESPACE = "heating_assertions"
MAX_ASSERTIONS = 4096
MAX_CHECKPOINT_BYTES = 1_048_576
ScopeKey = Annotated[str, Field(pattern=r"^[A-Za-z][A-Za-z0-9]*$", max_length=128)]
Digest = Annotated[str, Field(pattern=r"^[a-f0-9]{64}$")]
ShortText = Annotated[str, Field(max_length=128)]
ClearReceipt = tuple[str, str]


class HeatingCheckpointWriter:
    """Keep I/O off the evaluation callback and acknowledge only current receipts."""

    def __init__(
        self, writer: SnapshotWriter, save: Callable[[Mapping[str, Any]], None]
    ) -> None:
        self._writer = writer
        self._save = save
        self._owner = uuid4().hex
        self._writer.claim(self._owner)
        self._revision = 0
        self._latest: Mapping[str, Any] | None = None
        self._submitted: dict[str, ClearReceipt] = {}
        self._durable: dict[str, ClearReceipt] = {}
        self._waiting_since: float | None = None
        self._retry = False
        self.error: str | None = None

    def wait_for_prior_owner(self, seconds: float) -> bool:
        """Fence old writes before a new application owner reads its checkpoint."""
        return not self._writer.busy or self._writer.wait_for_progress(seconds)

    def observe(self, now: float, allowance: float) -> None:
        """Consume completion on the owner callback, with a bounded wait diagnosis."""
        result = self._writer.drain(self._owner)
        if result is not None and result.revision == self._revision:
            self._waiting_since = None
            self.error = result.error
            self._retry = result.error is not None
            if not self._retry:
                self._durable = self._submitted.copy()
        if self._waiting_since is not None and now - self._waiting_since >= allowance:
            self.error = "checkpoint_ack_timeout"

    def acknowledges(self, name: str, receipt: ClearReceipt) -> bool:
        """Match one committed generation to the original incident and attempt."""
        return self.error is None and self._durable.get(name) == receipt

    def submit(
        self,
        snapshot: Mapping[str, Any],
        receipts: Mapping[str, ClearReceipt],
        now: float,
    ) -> None:
        """Offer a complete snapshot while keeping only the latest unstarted write."""
        if snapshot == self._latest and not self._retry:
            return
        revision = self._revision + 1
        if not self._writer.enqueue(self._owner, revision, snapshot, self._save):
            self.error = "checkpoint_not_admitted"
            self._retry = True
            return
        self._revision = revision
        self._latest = snapshot
        self._submitted = dict(receipts)
        if self._waiting_since is None:
            self._waiting_since = now
        self._retry = False


class HeatingAssertion(BaseModel):
    """Keep the identity, timing debt and bounded cause of one heating assertion."""

    model_config = ConfigDict(
        strict=True, frozen=True, extra="forbid", allow_inf_nan=False
    )

    symptom_id: str = Field(max_length=300)
    fault_id: str = Field(max_length=128)
    rule: RuleKey
    installation: ScopeKey
    room: ScopeKey | None = None
    incident_id: str = Field(min_length=36, max_length=36)
    binding_fingerprint: Digest | None = None
    status: Literal["current", "retained", "unverified"]
    onset_utc: float | None = Field(default=None, ge=0)
    elapsed_seconds: float | None = Field(default=None, ge=0)
    cause: ShortText | None = None
    recovery_reference: float | ShortText | None = None

    @model_validator(mode="after")
    def _identity(self) -> HeatingAssertion:
        mechanism, fault_id, _ = RULES[self.rule]
        expected = f"Heating_{mechanism.removeprefix('sm_hsm_')}_{self.installation}"
        if self.room is not None:
            if self.rule not in {"R03", "R09"}:
                raise ValueError("Heating assertion rule does not have a room identity")
            expected += f"_{self.room}"
        if self.symptom_id != expected or self.fault_id != fault_id:
            raise ValueError(
                "Heating assertion identity disagrees with trusted rule scope"
            )
        if str(UUID(self.incident_id)) != self.incident_id:
            raise ValueError("Expected a canonical heating incident UUID")
        if self.status == "current" and self.binding_fingerprint is None:
            raise ValueError("Current heating assertions require a known binding")
        return self

    @property
    def key(self) -> str:
        """Distinguish retained evidence from a replacement with the same symptom ID."""
        return f"{self.symptom_id}:{self.incident_id}:{self.binding_fingerprint or 'unknown'}"

    @property
    def level(self) -> int:
        """Use the trusted severity of the rule that produced the assertion."""
        return RULES[self.rule][2]


class HeatingAssertionCheckpoint(BaseModel):
    """A complete generation of unresolved heating assertions."""

    model_config = ConfigDict(strict=True, frozen=True, extra="forbid")

    schema_version: Literal[1] = 1
    generation: int = Field(ge=0)
    records: dict[str, HeatingAssertion] = Field(
        default_factory=dict, max_length=MAX_ASSERTIONS
    )

    @field_validator("schema_version", mode="before")
    @classmethod
    def _version(cls, value: Any) -> Any:
        if type(value) is not int:
            raise ValueError("Heating assertion schema version must be an integer")
        return value

    @model_validator(mode="after")
    def _record_keys(self) -> HeatingAssertionCheckpoint:
        if any(key != record.key for key, record in self.records.items()):
            raise ValueError("Heating assertion record key disagrees with its identity")
        return self

    def encode(self) -> str:
        """Serialize complete finite UTF-8 data within the exact storage byte bound."""
        data = self.model_dump(mode="json", exclude_none=True)
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True)
        if len(payload.encode("utf-8")) > MAX_CHECKPOINT_BYTES:
            raise ValueError("Heating assertion checkpoint exceeds its byte bound")
        return payload


class HeatingAssertionStore:
    """Read and atomically replace a complete heating ledger in SQLite."""

    def __init__(self, database: SqliteStateDatabase) -> None:
        self.storage = database.record_store(NAMESPACE, max_bytes=MAX_CHECKPOINT_BYTES)

    def load(self) -> HeatingAssertionCheckpoint | None:
        """Return validated committed state or the absence of an initialized ledger."""
        payload = self.storage.load()
        if not payload:
            return None
        self._check_bytes(payload)
        return HeatingAssertionCheckpoint.model_validate(payload)

    def save(self, checkpoint: HeatingAssertionCheckpoint) -> None:
        """Validate complete state before replacing the previous durable generation."""
        payload = json.loads(checkpoint.encode())
        HeatingAssertionCheckpoint.model_validate(payload)
        self.storage.save(payload)

    @classmethod
    def decode(cls, payload: dict[str, Any]) -> HeatingAssertionCheckpoint:
        """Validate loaded ledger bytes before trusting assertion identities."""
        cls._check_bytes(payload)
        return HeatingAssertionCheckpoint.model_validate(payload)

    @staticmethod
    def _check_bytes(payload: Mapping[str, Any]) -> None:
        size = len(
            json.dumps(
                dict(payload), ensure_ascii=False, allow_nan=False, sort_keys=True
            ).encode("utf-8")
        )
        if size > MAX_CHECKPOINT_BYTES:
            raise ValueError("Heating assertion checkpoint exceeds its byte bound")


def _legacy_identity(symptom_id: str) -> tuple[str, str, str | None]:
    for rule, (mechanism, _, _) in RULES.items():
        prefix = f"Heating_{mechanism.removeprefix('sm_hsm_')}_"
        if symptom_id.startswith(prefix):
            installation, _, room = symptom_id[len(prefix) :].partition("_")
            return rule, installation, room or None
    raise ValueError("Unknown legacy heating assertion rule")


def assertions_from_runtime(snapshot: dict[str, Any]) -> HeatingAssertionCheckpoint:
    """Read unresolved v2 identities without reviving historical recovery samples."""
    if not snapshot:
        return HeatingAssertionCheckpoint(generation=0)
    version = snapshot.get("version")
    latches = snapshot.get("latches")
    incidents = snapshot.get("incidents")
    if type(version) is not int or version != 2:
        raise ValueError("Unsupported heating runtime version")
    if not isinstance(latches, dict) or not isinstance(incidents, dict):
        raise ValueError("Invalid heating runtime checkpoint")
    if len(latches) > MAX_ASSERTIONS:
        raise ValueError("Legacy heating checkpoint exceeds its record bound")
    contract = snapshot.get("contract")
    engines = snapshot.get("engines")
    owners = snapshot.get("incident_owners")
    if (
        not isinstance(contract, dict)
        or snapshot.get("fingerprint") != fingerprint(contract)
        or not isinstance(engines, dict)
        or not isinstance(owners, dict)
        or set(owners) != set(incidents)
    ):
        raise ValueError("Invalid heating runtime contract or incident owners")
    if set(latches) != contract_latches(contract):
        raise ValueError("Invalid original heating latch registry")
    systems, profiles = contract["systems"], contract["profiles"]

    records: dict[str, HeatingAssertion] = {}
    pending_owners = {
        owner: fault for fault, owner in owners.items() if isinstance(owner, str)
    }
    if len(pending_owners) != len(owners) or set(pending_owners) - latches.keys():
        raise ValueError("Missing legacy heating incident owner")
    for symptom_id, value in latches.items():
        if (
            not isinstance(symptom_id, str)
            or not isinstance(value, dict)
            or type(value.get("active")) is not bool
        ):
            raise ValueError("Invalid legacy heating latch")
        owner_fault = pending_owners.get(symptom_id)
        if not value["active"] and owner_fault is None:
            continue
        rule, installation, room = _legacy_identity(symptom_id)
        fault_id = RULES[rule][1]
        if owner_fault is not None and owner_fault != fault_id:
            raise ValueError("Legacy heating owner disagrees with trusted rule scope")
        binding = systems.get(installation)
        if not isinstance(binding, dict):
            raise ValueError("Heating assertion has no original installation")
        rooms = binding.get("rooms", {})
        profile_key = binding["profile"]
        rules = profiles[profile_key]["enabled_rules"]
        if rule not in rules or (room is not None and room not in rooms):
            raise ValueError("Heating assertion is outside its original contract")
        engine = engines.get(installation, {})
        episodes = engine.get("episodes", {}) if isinstance(engine, dict) else {}
        episode = episodes.get(symptom_id, {}) if isinstance(episodes, dict) else {}
        if not isinstance(episode, dict):
            raise ValueError("Invalid legacy heating need episode")
        record = HeatingAssertion.model_validate(
            {
                "symptom_id": symptom_id,
                "fault_id": fault_id,
                "rule": rule,
                "installation": installation,
                "room": room,
                "incident_id": incidents.get(fault_id),
                "status": "retained",
                "binding_fingerprint": snapshot["fingerprint"],
                "onset_utc": episode.get("onset_utc", value.get("asserted_at_utc")),
                "elapsed_seconds": episode.get("elapsed_seconds"),
                "cause": value.get("asserted_cause"),
                "recovery_reference": episode.get("reference_target"),
            }
        )
        records[record.key] = record
    if set(incidents) != {item.fault_id for item in records.values()}:
        raise ValueError("Legacy heating incident has no trusted assertion")
    checkpoint = HeatingAssertionCheckpoint(generation=0, records=records)
    checkpoint.encode()
    return checkpoint


def load_heating_assertions(
    database: SqliteStateDatabase, legacy_path: str | Path
) -> HeatingAssertionCheckpoint | None:
    """Use a committed ledger in preference to older runtime state, even when empty."""
    ledger = HeatingAssertionStore(database).storage
    committed = ledger.load_committed()
    if committed is not None:
        return HeatingAssertionStore.decode(committed)

    runtime = database.store(
        "heating_monitor_state", legacy_path, max_bytes=MAX_CHECKPOINT_BYTES
    )
    try:
        snapshot, committed = runtime.load_linked(ledger)
        if snapshot is None and committed is None and Path(legacy_path).exists():
            runtime.load()
            # The legacy import can overlap the first authoritative commit.
            snapshot, committed = runtime.load_linked(ledger)
    except (OSError, ValueError, TypeError):
        committed = ledger.load_committed()
        if committed is None:
            raise
        return HeatingAssertionStore.decode(committed)
    if committed is not None:
        return HeatingAssertionStore.decode(committed)
    return assertions_from_runtime(snapshot) if snapshot else None


class HeatingRuntimeStore:
    """Use a single durable generation for runtime state and heating assertions."""

    def __init__(self, runtime: SqliteStateStore) -> None:
        self._runtime = runtime
        self._ledger = HeatingAssertionStore(runtime.database).storage
        self.assertions: HeatingAssertionCheckpoint | None = None
        self.bindable_keys: set[str] = set()
        self.generation_mismatch = False
        self.ready = False
        self._generation: int | None = None
        self._retained: dict[str, HeatingAssertion] = {}
        self._current: dict[str, HeatingAssertion] = {}

    def load_runtime(self) -> tuple[bool, dict[str, Any]]:
        """Prefer the ledger even when an older runtime still reports active danger."""
        try:
            runtime, ledger = self._runtime.load_linked(self._ledger)
        except (OSError, ValueError, TypeError):
            # Corrupt runtime bytes must not conceal independently valid assertions.
            ledger = self._ledger.load_committed()
            if ledger is not None:
                self.assertions = HeatingAssertionStore.decode(ledger)
            raise
        existed = runtime is not None
        if runtime is None and ledger is None:
            # Import first, then inspect the linked generation again. A new
            # authoritative ledger wins even if it appeared during import.
            self._runtime.load()
            runtime, ledger = self._runtime.load_linked(self._ledger)
        if ledger is None:
            snapshot = runtime if runtime is not None else {}
            if snapshot:
                self.assertions = assertions_from_runtime(snapshot)
                if "ledger_generation" in snapshot:
                    self.generation_mismatch = True
                    return False, {}
                self.bindable_keys = set(self.assertions.records)
            return existed, snapshot

        self.assertions = HeatingAssertionStore.decode(ledger)
        self._generation = self.assertions.generation
        if (
            runtime is not None
            and type(runtime.get("ledger_generation")) is int
            and runtime["ledger_generation"] == self._generation
        ):
            projected = assertions_from_runtime(runtime).records
            expected = {
                key
                for key, record in self.assertions.records.items()
                if record.status == "current"
            }
            if projected.keys() == expected:
                self.bindable_keys = expected
                return True, runtime
        self.generation_mismatch = True
        return False, {}

    def select_current(self, current_keys: set[str]) -> None:
        """Keep every unbound historical assertion outside the new evaluation scope."""
        records = self.assertions.records if self.assertions else {}
        self._current = {
            key: record for key, record in records.items() if key in current_keys
        }
        self._retained = {
            key: record.model_copy(update={"status": "retained"})
            if record.status == "current"
            else record
            for key, record in records.items()
            if key not in current_keys
        }
        self.ready = True

    def save(self, snapshot: Mapping[str, Any]) -> None:
        """Commit ledger and runtime together, preserving records outside the owner."""
        if not self.ready:
            raise ValueError("Heating assertion owner has not reconciled startup")
        generation = (self._generation or 0) + 1
        runtime = {**snapshot, "ledger_generation": generation}
        current = {
            key: record.model_copy(update={"status": "current"})
            for key, record in assertions_from_runtime(runtime).records.items()
        }
        if current.keys() & self._retained.keys():
            raise ValueError(
                "A current checkpoint cannot replace a retained heating assertion"
            )
        known = {
            (record.symptom_id, record.incident_id): record
            for record in self._current.values()
        }
        for key, record in current.items():
            previous = known.get((record.symptom_id, record.incident_id))
            if previous is None:
                continue
            current[key] = record.model_copy(
                update={
                    "onset_utc": previous.onset_utc
                    if previous.onset_utc is not None
                    else record.onset_utc,
                    "cause": previous.cause
                    if previous.cause is not None
                    else record.cause,
                }
            )
        checkpoint = HeatingAssertionCheckpoint(
            generation=generation, records={**self._retained, **current}
        )
        self._runtime.save_linked(
            runtime,
            self._ledger,
            json.loads(checkpoint.encode()),
            expected_generation=self._generation,
        )
        self._generation = generation
        self._current = current
