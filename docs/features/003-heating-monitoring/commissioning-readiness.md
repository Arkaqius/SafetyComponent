# Heating Monitoring commissioning record

The public [installation example](../../../backend/config/user_config.example.yml) declares generic heating inputs with the Diagnostic profile and disables C-HVAC by default. It demonstrates mapping structure. There is no reviewed installation evidence in the example.

For each installation, record the relationship between the source, actual circuit or room, original sample timing, interpretation and reviewed policy. Use the existing [provenance procedure](<../Heating Input Provenance.md>) and [verification cases](verification.json).

| Path | Evidence required at commissioning |
| --- | --- |
| Source supervision | Producer meaning and cadence, original timestamps, contact semantics, and measured age and decision budgets for admitted sources. |
| Room need and controller request | Independent observations of current room temperature, effective target, permission and the request assigned to the same circuit. |
| Boiler response and output | Physical boiler response, CH/DHW distinction, measured flow temperature, requested flow target, bounded inhibition and equipment policy. |
| Distribution and room delivery | Actual pump and load semantics, hydraulic topology, room/circuit bindings and evidence of a delivery attempt and recovery. |
| Device interpretation and thermal limits | Model/firmware-specific current code meanings and reviewed equipment limits, units and protection allocations. |

Record the exact candidate revision and target, approved configuration fingerprint, fixture or observation used per case, and the expected and observed outcomes. Keep source proof, calibrated policy, system verification and operator acceptance separate. Use the agreed restoration conditions for authorized isolated-target work.
