# Feature 004 verification procedure

Use the reviewed checkout, repository development dependencies and the Node version from [frontend/.nvmrc](../../../frontend/.nvmrc). Run in a local or simulated environment with fixture inputs, an injected monotonic clock and transport/actuator spies. Save the exact revision, test selectors and results using the [evidence runner](../../WORKFLOW_EVIDENCE.md). [Verification cases](verification.json) specify the expected outcomes. Ranges include both ends.

## Weather timing

Run from the root.

```powershell
python -m pytest -q backend/tests/test_weather_response_timing.py backend/tests/test_external_hazard_policy.py backend/tests/test_external_hazard_config.py backend/tests/test_external_api_runtime.py
```

For `F004-V-SW-001–003` and `F004-V-SYS-001`, run modeled and official input fixtures, early and late opening, stale/failed provider observations and invalid timing settings. Capture start, dispatch, both qualification onsets, decision and HA completion. Record 119/120/121 s outcomes and verify failure is visible. Present timely and failed outcomes to the reviewer for `F004-V-STK-001`.

## Indoor recovery and retention

```powershell
python -m pytest -q backend/tests/test_indoor_clear_authority.py backend/tests/test_indoor_retained_state.py backend/tests/test_internal_environmental_hazard_startup.py backend/tests/test_appdaemon_indoor_event_contract.py
```

Exercise `F004-V-SW-004–015` and `F004-V-SW-024–031` with producer event fixtures, a monotonic clock at 29.999/30 s, failed and superseded exact acknowledgements, component disable, legacy migration and restart with or without the process witness. Capture first publication, retained totals, gas restriction and locale output. Present historical off and physical recovery for `F004-V-STK-002`.

### Applied detector removal

Use the configuration compiler and startup fixtures with a known applied inventory, an active gas alarm and an independently induced detector-health fault. Save an authorized configuration that removes that detector. Run the same path with an explicit empty detector map, a missing detector section, an unsaved draft, a rejected configuration, a disabled component and same-key replacement. Capture the effective inventory, durable owner generation, first MQTT active summary, fault aggregate and gas restriction. Use a second active gas detector in one scenario and only attributable gas history in another. Check that the removed detector retires only on the accepted explicit change and that no physical HEAL, notification replay or output command follows.

For `F004-V-SYS-002–005` and the applicable SW cases, interrupt storage before commit and after commit before first publication. Test failed and superseded writes, stale journal activation, re-added key with fresh positive evidence and legacy migration without a prior inventory. Confirm no old incident returns and current other contributors remain active. Present the removed, disabled and rejected-change views to the operator for `F004-V-STK-003`. Keep the prior case results for unchanged behavior and record new results for the changed expectations.

For `F004-V-SW-011`, use a temporary SQLite database and run successive
batches of add, alarm, remove and restart cycles with new detector identities
and other namespaces held constant. Include a crash before journal reconciliation
and one after durable reconciliation. Record live record counts, checkpoint
bytes and the combined database/WAL size at the same idle point after each batch.
After warm-up, equal workloads shall reuse space without accumulating retired
rows or growing the database and WAL with each batch. Verify the 4096-record
and 1 MiB limits and that stale frames never reactivate a retired contribution.

## Admission, delivery and durability

```powershell
python -m pytest -q backend/tests/test_fault_manager.py backend/tests/test_system_notification_recovery.py backend/tests/test_service_dispatcher.py backend/tests/test_appdaemon_service_contract.py backend/tests/test_notification_async_lifecycle.py backend/tests/test_mqtt_projection.py backend/tests/test_snapshot_writer.py
```

For `F004-V-SW-016–018`, `F004-V-SW-032–039` and `F004-V-SYS-006–007`, inject publication and storage failures, saturation, hanging and reentrant callbacks, reload and consent invalidation. Capture resource counts, ordering, elapsed time, acceptance and durability separately. Exercise the supported packaged AppDaemon callback in a non-household harness for SW-032. Present continuing danger, successful independent response and delivery failure for `F004-V-STK-004`.

## Lifecycle, permissions and startup

```powershell
python -m pytest -q backend/tests/test_shared_safety_lifecycle.py backend/tests/test_recovery_manual_contract.py backend/tests/test_recovery_dispatch.py backend/tests/test_startup_grace.py
```

For `F004-V-SW-019–023`, `F004-V-SW-040–042` and `F004-V-SYS-008–009`, repeat start/stop, disable siblings sharing inputs, deliver obsolete callbacks, exercise expired consent and simulate startup completion or invalidation. Compare input counts, cancellation handles, identifiers and publication/actuator spy counts. Present the six-family outcomes for `F004-V-STK-005`.

Existing selectors establish the baseline. Add targeted cases for uncovered permutations before claiming coverage, including combined owner startup, full UI locale/payload fixtures and any packaged adapter case absent from the stub suite. Record each nonpassing or unexecuted case individually. Capture stakeholder observations separately from author results.

## Regression and target evidence

Run `python -m ruff check backend`, `python -m mypy` and `python -m pytest backend/tests` at the root. From `frontend/`, run `npm test`, `npm run typecheck`, `npm run lint -- --max-warnings=0`, `npm run format:check` and `npm run build`.

Where live system evidence is required, the [release workflow](../../RELEASE_WORKFLOW.md) and [verification runbook](../../../safety_component/DOCS.md#verification) govern. Record the exact candidate, isolated target, configuration fingerprint, case IDs, time window and authorized actions. Agree on stop and restoration procedures before exercising faults or restarts. Confirm restoration and report deployed evidence separately.
