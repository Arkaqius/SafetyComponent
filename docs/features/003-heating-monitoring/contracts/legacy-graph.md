# Restoring the Heating Monitoring task graph

Use the existing Beads bindings `spec/003/T001` through `spec/003/T061`. Each `Tnnn` maps to the identical `Tnnn` in the restored graph. Preserve the Beads issue IDs, direct blocking edges, parent epic, task status, and historical evidence. The R04 storage fix is separately tracked under `sc-sk36a813edd5f8d8b9281a.1` and supplies part of the T010/T015 verification scope.

The legacy import left the task file arrays empty. The current registrar requires explicit repository-relative file paths. Review the affected files and case IDs for each task before binding the graph to these artifacts. Keep the archived descriptions and fingerprints as migration evidence. Update task metadata and fingerprints only for the reviewed path and requirement mappings. Validate the ordered graph and use the exact approved artifact revisions to publish and check it.

| Archived reference | Current review or evidence owner |
| --- | --- |
| `CONTRIBUTING.md` | `AGENTS.md` is the current contributor guide. |
| `docs/features/003-heating-monitoring/tasks.md` | Beads owns task status and acceptance references. Keep raw execution evidence outside the reviewed artifacts. |
| SYS, SSRD and Heating System Monitoring architecture `.md` files | The corresponding current `.sdoc` files own the normative requirements. |
| `docs/HEATING_MONITOR_DELIVERY.md` | The current heating architecture and the 003 review plan own delivery requirements and sequencing. |

Review the T008–T018 persistence and startup cases as the first implementation outcome. Keep T019–T028 timing, T029–T041 qualification, T042–T053 operator evidence and T054–T061 integration and commissioning under their current prerequisites. Software verification, target qualification and human acceptance retain their separate evidence and gates.
