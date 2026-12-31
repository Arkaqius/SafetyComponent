# Implementation plan for Safety Timing and Indoor Alarm Retention

- **Branch** `feature/004-requirements-adoption`
- **Approved specification revision** `3ecc087528ec58301d8d3e6c7d98cf7f6ed1ba75274370a8b9855730813e733f`
- **Specification commit** `4ef8ab2`

## Summary

Build on the verified weather, indoor recovery and retained-source labeling checkpoints. Apply detector removal through the same validated installation configuration path and durable indoor owner boundary. Before publishing active state, reconcile removed contributions and retain all unrelated danger and restrictions. [Specification](spec.md) · [Requirements](requirements.sdoc)

## Technical context

Use the repository Python 3.10+ backend, supported AppDaemon adapter, existing SQLite owner stores and MQTT topics, and React/Vite operator UI with the pinned Node version. Use the existing clock, storage, transport and AppDaemon test fixtures. Keep system policy in system configuration and bindings in installation configuration. The [data model](data-model.md) and [interface contract](contracts/owner-and-adapter.md) describe the ownership boundaries.

## Constitution check

| Principle | Implementation and evidence |
| --- | --- |
| Documentation first | The user approved the specification. Review this plan before task registration. |
| Typed Python | Reuse current typed owners and adapters. Run Ruff and mypy. |
| Verify before deployment | Run the [verification procedure](quickstart.md) in a non-household environment. Record candidate, target and explicit authorization separately for deployed verification. |
| Scoped changes | Keep frontend patterns, Polish UI and EN/PL/DE runtime semantics. Preserve stable IDs and installation contracts. |
| Explicit safety contracts | Preserve positive alarms during faults, require authoritative current recovery, retire only proven removed contributions and enforce existing dispatch permissions. |

## Project structure and decisions

| Outcome | Existing implementation surfaces | Decision |
| --- | --- | --- |
| Weather timing and source validity | `backend/components/external_apis/`, `backend/components/safetycomponents/external_hazard/` | F004-ADR-001 |
| Indoor evidence, persistence and operator projection | `backend/configuration_model.py`, `backend/components/app_config_validator/`, indoor owner, FaultManager, bootstrap and `frontend/src/` | F004-ADR-002, F004-ADR-005 |
| Fault admission and delivery | `backend/components/core/`, fault, notification, recovery and MQTT managers | F004-ADR-003 |
| Lifecycle and dispatch authorization | `backend/components/safetycomponents/core/`, six component adapters and recovery manager | F004-ADR-004 |

See [architecture decisions](architecture.sdoc) and [design basis](research.md).

## Execution sequence

1. Reconcile the [Beads graph revision](contracts/beads-revision.md) against the reviewed artifacts. Preserve existing issue identity, completed evidence and direct dependencies.
2. Record expected retirement and retention outcomes by case, then reproduce the removed-detector failure on the existing baseline. Use the unfiltered validated detector inventory, existing indoor store and existing bootstrap reconciliation.
3. Verify approved cases with no-command spies and first-publication capture in [quickstart](quickstart.md). Keep the new retirement outcome and the outstanding retained-source acceptance independently traceable.
4. Continue isolated response and shared lifecycle batches and run all applicable regression gates. Record operator and any separately authorized deployed evidence independently.

## Complexity tracking

Use the existing storage namespace and configuration format. Evolve the owner checkpoint with migration from v1/v2 and explicit retirement evidence. Preserve runtime identifiers, raw state codes, notification semantics and existing dispatch authorization.

## Storage budget

The indoor checkpoint keeps its combined limit of 4096 records and 1 MiB,
including the applied inventory and retirement proof. Replace the previous
inventory in place. Keep only the retirement proof needed to block replay and
put operator-readable incident history in the existing bounded history.

After durable reconciliation of every journal that can restore an incident,
discard proof that no remaining frame or pending writer can use to restore it.
If proof cannot be discarded and would exceed a limit, report a persistence
fault and retain the prior active state. Preserve reusable SQLite pages and
the current shared-database maintenance policy. Measure both the database and
WAL during repeated changes, with other namespaces held constant.
