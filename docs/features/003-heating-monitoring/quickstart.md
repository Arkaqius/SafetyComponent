# Heating Monitoring 003 verification

Use the repository Python environment and the bundled AppDaemon stub. Use fictional entity bindings, calibrated fixture policy, controllable wall and monotonic clocks, and an isolated SQLite store. Record the input revision and full check output with the [local evidence runner](../../WORKFLOW_EVIDENCE.md).

## First acceptance batch

1. For `HSM003-US3-AC1`, create and persist an R04 incident. Confirm that restarting with the same configuration preserves its original identity. Repeat after removing the rule. Observe initial fault publication and compare activation, evaluation and identity. Extend the batch to replacement bindings, removed rooms and installations, and disabled C-HVAC.
2. For `HSM003-US3-AC2`, drive fresh issued-request and no-response observations with failed load and failed save. Check the `SET` event and persistence diagnostic independently. With an active fault, supply fresh recovery observations and fail the necessary durable write. Check that the fault stays active and no `CLEAR` occurs. For coordinator work, delay a CLEAR acknowledgement until after a newer SET and assert that the newer incident remains effective.
3. For `HSM003-US3-AC3`, inspect the first authoritative fault projection and response calls after restart. Confirm original incident identity, original timing debt, zero observed recovery duration from downtime and zero replayed responses. Keep existing fault and C-TEMP behavior in the regression batch.

The R04 regression selectors are `test_fresh_no_response_sets_fault_during_storage_failure` in `backend/tests/test_heating_output.py` and `test_failed_response_clear_commit_preserves_activation_and_need` in `backend/tests/test_heating_rules.py`. They are introduced by, or already present in the base of, PR #56. Use the remaining `backend/tests/test_heating_*.py` suites for qualification, timing and persistence controls.

## Remaining acceptance

Use `verification.json` and the existing architecture checks HSM-V01 through HSM-V10 to identify expected outcomes. Compare diagnostic, partial and qualified bindings, timing boundaries with and without restart, and operator evidence in mock desktop and mobile browsers. Reconcile allocated source supervision to 60 s and heating-loss detection, decision and notification to 1,800 s including all required reserves. Observe the configured limits through the relevant fixtures and record case-level results.

System and stakeholder acceptance are separate records. Use the exact authorized candidate, isolated target, configuration fingerprint, allowed actions and restoration steps when system verification requires live conditions. Document qualified source semantics, actual source timing, reviewed policy and observed outcomes in the commissioning record. Preserve independent room-temperature and native appliance protection.
