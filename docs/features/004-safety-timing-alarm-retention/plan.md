# Implementation plan for Safety Timing and Indoor Alarm Retention

- **Branch** `feature/004-requirements-adoption`
- **Approved specification revision** `289d8b28b1ff2b498c9e84e1fa0650f84943dd7b80a14c239d5def193ee51233`

## Summary

Verify the 0.4.0 baseline against the [specification](spec.md) and [requirements](requirements.sdoc). Close confirmed gaps in complete weather timing, indoor retention, isolated response and shared lifecycle in that order where dependencies require it. Record the expected result and reproduce each confirmed gap before changing runtime code.

## Technical context

Use the repository Python 3.10+ backend, supported AppDaemon adapter, existing SQLite owner stores and MQTT topics, and React/Vite operator UI with the pinned Node version. Use the existing clock, storage, transport and AppDaemon test fixtures. Keep system policy in system configuration and bindings in installation configuration. The [data model](data-model.md) and [interface contract](contracts/owner-and-adapter.md) describe the ownership boundaries.

## Constitution check

| Principle | Implementation and evidence |
| --- | --- |
| Documentation first | The user approved the specification. Review this plan before task registration. |
| Typed Python | Reuse current typed owners and adapters. Run Ruff and mypy. |
| Verify before deployment | Run the [verification procedure](quickstart.md) in a non-household environment. Record candidate, target and explicit authorization separately for deployed verification. |
| Scoped changes | Keep frontend patterns, Polish UI and EN/PL/DE runtime semantics. Preserve stable IDs and installation contracts. |
| Explicit safety contracts | Preserve positive alarms during faults, require authoritative current recovery and enforce existing dispatch permissions. |

## Project structure and decisions

| Outcome | Existing implementation surfaces | Decision |
| --- | --- | --- |
| Weather timing and source validity | `backend/components/external_apis/`, `backend/components/safetycomponents/external_hazard/` | F004-ADR-001 |
| Indoor evidence, persistence and operator projection | `backend/components/safetycomponents/internal_environmental_hazard/`, bootstrap and `frontend/src/` | F004-ADR-002 |
| Fault admission and delivery | `backend/components/core/`, fault, notification, recovery and MQTT managers | F004-ADR-003 |
| Lifecycle and dispatch authorization | `backend/components/safetycomponents/core/`, six component adapters and recovery manager | F004-ADR-004 |

See [architecture decisions](architecture.sdoc) and [design basis](research.md).

## Execution sequence

1. Bind the baseline to the approved plan revision and exact checkout. Record current outcomes by case and classify missing evidence separately from runtime defects.
2. Verify shared admission, completion, persistence and lifecycle boundaries first when they block an end-to-end case. Keep each confirmed correction and its regression evidence in the same Beads outcome.
3. Accept weather, indoor retention, response isolation and shared lifecycle as coherent outcome batches. Report each case individually and wait for any explicit human acceptance required by the case.
4. Run full applicable backend/frontend regressions and confirm no protected contract drift. Use the repository release and recovery workflow for any separately authorized deployment.

## Complexity tracking

The design uses existing managers and storage namespaces. No new service, worker per timeout or change to runtime identifiers is required.
