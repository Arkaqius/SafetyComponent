"""Compatibility checks for durable heating evidence across additive upgrades."""

from __future__ import annotations

import hashlib
import json
import re
from typing import Any

from .engine import RULES
from .schema import RULE_POLICY_FIELDS


def fingerprint(config: dict[str, Any]) -> str:
    """Hash the semantic contract independently of presentation labels."""
    return hashlib.sha256(json.dumps(config, sort_keys=True).encode()).hexdigest()


def compatible_contract(old: Any, new: Any, *, field: str = "") -> bool:
    """Accept additions while preserving every previously admitted contract."""
    if isinstance(old, dict) and isinstance(new, dict):
        if old.get("diagnostic_only", False) != new.get("diagnostic_only", False):
            return False
        return all(
            key in new and compatible_contract(value, new[key], field=key)
            for key, value in old.items()
            if key != "diagnostic_only"
        )
    if field == "enabled_rules" and isinstance(old, list) and isinstance(new, list):
        return set(old) <= set(new)
    if field in RULE_POLICY_FIELDS.values() and old is None:
        return True
    return old == new


def contract_latches(contract: dict[str, Any]) -> set[str]:
    """Derive valid symptom identities without trusting the stored latch keys."""
    systems, profiles = contract.get("systems"), contract.get("profiles")
    if not isinstance(systems, dict) or not isinstance(profiles, dict):
        raise ValueError("Invalid heating installation or profile registry")
    symptoms: set[str] = set()
    for installation, system in systems.items():
        if not isinstance(system, dict) or not _scope_key(installation):
            raise ValueError("Invalid historical heating installation")
        rooms = system.get("rooms")
        profile_key = system.get("profile")
        profile = profiles.get(profile_key) if isinstance(profile_key, str) else None
        rules = profile.get("enabled_rules") if isinstance(profile, dict) else None
        if (
            not isinstance(rooms, dict)
            or not all(_scope_key(room) for room in rooms)
            or not isinstance(rules, list)
            or not rules
            or len(rules) > len(RULES)
        ):
            raise ValueError("Invalid historical heating rule or room registry")
        if any(not isinstance(rule, str) or rule not in RULES for rule in rules) or len(
            set(rules)
        ) != len(rules):
            raise ValueError("Unrecognized or duplicate historical heating rule")
        diagnostic_only = system.get("diagnostic_only", False)
        if type(diagnostic_only) is not bool:
            raise ValueError("Invalid historical heating admission")
        if diagnostic_only:
            rules = ["R01"]
        for rule in rules:
            mechanism = RULES[rule][0].removeprefix("sm_hsm_")
            prefix = f"Heating_{mechanism}_{installation}"
            if rule in {"R03", "R09"} and rooms:
                symptoms.update(f"{prefix}_{room}" for room in rooms)
            else:
                symptoms.add(prefix)
    return symptoms


def _scope_key(value: Any) -> bool:
    return (
        isinstance(value, str)
        and re.fullmatch(r"[A-Za-z][A-Za-z0-9]*", value) is not None
    )


def project_unchanged_installations(
    snapshot: dict[str, Any],
    current: dict[str, Any],
    bindings: dict[str, tuple[str, str, str]],
    fault_ids: dict[str, str],
) -> dict[str, Any]:
    """Restore deadlines only for installations with their original contract.

    Assertions outside the returned runtime scope remain in the authoritative
    ledger. A changed installation starts a new evaluation and cannot clear an
    older assertion even when it reuses a symptom ID.
    """
    old = snapshot["contract"]
    old_systems, old_profiles = old["systems"], old["profiles"]
    engines, latches = snapshot["engines"], snapshot["latches"]
    pending = snapshot.get("quality_pending")
    if not isinstance(pending, dict) or set(pending) - latches.keys():
        raise ValueError("Invalid heating cause qualification")
    if set(engines) != set(old_systems):
        raise ValueError("Invalid heating engine registry")
    current_systems, current_profiles = current["systems"], current["profiles"]
    stable = {
        key: system
        for key, system in old_systems.items()
        if key in current_systems
        and compatible_contract(system, current_systems[key])
        and system["profile"] in current_profiles
        and compatible_contract(
            old_profiles[system["profile"]], current_profiles[system["profile"]]
        )
    }
    timing = ("evaluation_interval_seconds", "maximum_clock_drift_seconds")
    if not stable or any(old.get(field) != current.get(field) for field in timing):
        return {}
    projected_latches = {
        name: latch
        for name, latch in latches.items()
        if name in bindings and bindings[name][0] in stable
    }
    owners: dict[str, str] = {}
    incidents: dict[str, str] = {}
    old_owners = snapshot["incident_owners"]
    for fault_id, incident_id in snapshot["incidents"].items():
        owner = old_owners[fault_id]
        if owner not in projected_latches:
            owner = next(
                (
                    name
                    for name, latch in projected_latches.items()
                    if latch["active"] and fault_ids[name] == fault_id
                ),
                "",
            )
        if owner:
            owners[fault_id] = owner
            incidents[fault_id] = incident_id
    contract = {
        **current,
        "systems": stable,
        "profiles": {
            system["profile"]: old_profiles[system["profile"]]
            for system in stable.values()
        },
    }
    return {
        **snapshot,
        "contract": contract,
        "fingerprint": fingerprint(contract),
        "latches": projected_latches,
        "engines": {key: engines[key] for key in stable},
        "quality_pending": {
            name: causes
            for name, causes in pending.items()
            if name in projected_latches
        },
        "incidents": incidents,
        "incident_owners": owners,
    }
