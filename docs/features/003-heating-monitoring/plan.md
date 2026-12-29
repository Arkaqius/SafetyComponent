# Heating Monitoring plan for v0.4.0

## Scope and source

Review the read-only chain from permitted room need through controller request and boiler response to delivered room heat. Keep existing C-TEMP coverage independent. Review the [StrictDoc index](<../Heating Monitoring - Review.sdoc>) alongside the [normative architecture](<../Heating System Monitoring - Architecture.sdoc>), [HARA](<../../sys/SafetyConcept - HARA.sdoc>), [SYS](<../../sys/SafetyConcept - SYS.sdoc>) and [SSRD](<../../sys/SafetyComponent - SSRD.sdoc>). The legacy 003 specification, plan and task graph are available at Git revision `0fcfa8a05d80fb848decd12fdd251a13b9a6c096`.

Use the existing Beads epic `sc-sk36a813edd5f8d8b9281a` and task IDs. T001–T003 reconcile the archived paths and completion criteria with current sources and evidence. Record any approved path or graph revision with the affected legacy IDs before changing task prerequisites. This plan is the review input for those tasks.

The [specification](spec.md) maps the legacy scenarios to current [feature obligations](requirements.sdoc). The [design decisions](architecture.sdoc) allocate startup retention, bounded storage ordering and diagnostic projection. Use the [case manifest](verification.json) and [verification procedure](quickstart.md) for graph review and acceptance. The local safety behavior remains governed by the existing SYS, SSRD and architecture sources.

## Work sequence

1. Reconcile persistence, deadline, coverage and diagnostic acceptance against the current requirements. Use the existing test cases and record the missing cases before implementation.
2. Verify positive detection during storage failure under T010 and T015. In the baseline at `36265ad`, qualified R04 observations publish SET with working storage. Equivalent fresh observations leave the latch inactive after either a failed write or failed restore. Address storage degradation and nonthermal positive detection together. Review the T012 storage coordinator contract for bounded evaluation and completion ordering.
3. Verify preservation through reconfiguration and restart, then acceptance of room need, request, response and delivery. Keep unresolved timers tied to the original episode. Verify the total applicable 60 s supervision and 1,800 s heating-loss allocations, including the reserved acquisition, evaluation and notification time.
4. Verify operator diagnostics for partial or unavailable coverage, active and retained danger, original observations, reasons and current recovery evidence. Keep phase, coverage and active danger independent. Verify EN/PL/DE runtime semantics and desktop/mobile presentation.
5. Assemble the commissioning record. Document source meaning, original observation time and cadence, independence, system and room bindings, calibrated envelope and timing, and evidence for each admitted rule. The example uses a disabled diagnostic profile and generic bindings. Target qualification requires an authorized exact candidate, isolated installation and recorded restoration conditions.

## Local verification of the first fix

| Case | Requirement and architecture checks | Observable result |
| --- | --- | --- |
| HSM-V08 / R04 with failed write | SWR-HSM-008, SWR-HSM-017, SWR-HSM-026 | With a fresh qualified request and no measured response, R04 publishes SET within the fixture allowance. Persistence degradation remains visible. |
| HSM-V08 / R04 with failed restore | SWR-HSM-008, SWR-HSM-020, SWR-HSM-026 | Fresh observations can qualify SET. Restore uncertainty is visible and historical evidence cannot qualify recovery. |
| HSM-V06 / failed CLEAR | SWR-HSM-015, SWR-HSM-016, SWR-HSM-019 | Failed durable clear preserves the active incident and emits no CLEAR. Recovery completes only with fresh comparable evidence and an acknowledged matching state transition. |
| HSM-V08 / restart and retention | SWR-HSM-019, SWR-HSM-020 | Original incident and budget survive restart and reconciliation. Downtime contributes no recovery samples. |
| HSM-V10 / isolation | SWR-HSM-025, SWR-HSM-026 | Persistence failure or delay leaves other mechanisms able to evaluate. The fixture records zero heating control calls. |

Use controlled time and the mock AppDaemon fixtures under `backend/tests`. Verify the focused reproduction and failure controls first, then run all heating backend tests and the affected shared fault and persistence checks. Capture raw output and revision in the [evidence runner](../../WORKFLOW_EVIDENCE.md) and link it from the affected Beads tasks. Record installation qualification and human review independently of local software results.
