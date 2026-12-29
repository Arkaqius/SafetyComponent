"""Describe source qualification without treating saved bindings as applied truth."""

from __future__ import annotations

import json
from typing import Any

from pydantic import ValidationError

from .engine import RULES
from .schema import (
    HeatingConfig,
    HeatingInstallation,
    required_inputs,
)

MAX_QUALIFICATION_METADATA_BYTES = 64 * 1024


def saved_heating_qualification(
    calibration: dict[str, Any], source: Any, *, enabled: bool
) -> dict[str, Any]:
    """Return bounded, read-only qualification metadata for the saved source."""
    systems: dict[str, Any] = {}
    result: dict[str, Any] = {
        "schema_version": 1,
        "source": "saved",
        "component_enabled": enabled,
        "systems": systems,
        "truncated": False,
    }
    if not isinstance(source, dict):
        result["error"] = "invalid_mapping"
        return result
    try:
        policies = HeatingConfig.model_validate(calibration)
    except ValidationError:
        result["error"] = "invalid_system_policy"
        return result
    result["system_total"] = len(source)
    for key in sorted(source)[: policies.maximum_systems]:
        try:
            system = HeatingInstallation.model_validate(source[key])
            profile = policies.profiles.get(system.profile)
            if profile is None:
                systems[key] = {"status": "invalid", "reasons": ["unknown_profile"]}
            else:
                payload = policies.model_dump()
                payload["systems"] = {key: system.model_dump()}
                try:
                    HeatingConfig.model_validate(payload)
                except ValidationError:
                    status = "invalid"
                else:
                    status = (
                        "diagnostic_only"
                        if profile.enabled_rules == ["R01"]
                        else "evidence_reviewed"
                        if system.qualification is not None
                        else "evidence_missing"
                    )
                rules = []
                for rule in RULES:
                    selected = rule in profile.enabled_rules
                    roles = (
                        sorted(required_inputs(rule, profile.rule_policy(rule)))
                        if selected and rule != "R01"
                        else []
                    )
                    rules.append(
                        {
                            "key": rule,
                            "status": status
                            if selected and rule != "R01"
                            else "diagnostic_only"
                            if selected
                            else "excluded",
                            "required_roles": roles,
                        }
                    )
                systems[key] = {
                    "profile": system.profile,
                    "policy_fingerprint": profile.policy_fingerprint(),
                    "status": status,
                    "rules": rules,
                }
                bindings = system.evidence_inputs()
                reviewed = system.qualification.bindings if system.qualification is not None else {}
                systems[key]["binding_total"] = len(bindings)
                systems[key]["bindings"] = {
                    role: (
                        "invalid" if status == "invalid"
                        else "diagnostic_only" if bindings[role].freshness == "availability_only"
                        else "evidence_reviewed" if role in reviewed
                        else "evidence_missing"
                    )
                    for role in sorted(bindings)[:192]
                }
        except ValidationError:
            systems[key] = {"status": "invalid", "reasons": ["invalid_bindings"]}
        if (
            len(json.dumps(result, ensure_ascii=False).encode("utf-8"))
            > MAX_QUALIFICATION_METADATA_BYTES - 16
        ):
            del systems[key]
            break
    result["truncated"] = len(systems) < len(source) or any(
        system.get("binding_total", 0) > 192 for system in systems.values()
    )
    return result
