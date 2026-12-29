# Heating Monitoring 003 scope

Operators need to tell whether heat is required, requested, produced and delivered, and whether a previous warning still needs action. Cooling, automatic mitigation, actuator control and failover are outside this scope. C-TEMP and native appliance protections keep their existing responsibilities.

The [feature requirements](requirements.sdoc) allocate review cases to the existing C-HVAC obligations in the [StrictDoc index](<../Heating Monitoring - Review.sdoc>). They preserve SYS-SR-HSM and SWR-HSM identifiers and the SG-003, SG-010 and SG-012 budgets. The archived scope and twelve acceptance scenarios are at `0fcfa8a05d80fb848decd12fdd251a13b9a6c096`.

| Legacy story and functional scope | Feature obligations | Canonical anchors |
| --- | --- | --- |
| US1 and FR-002/003/004/016/018. Recognize diagnostic coverage, validate rule admission and distinguish remaining commissioning work. | HSM003-SYS-001 and HSM003-SW-001–003 | SYS-SR-HSM-001/002/017 and SWR-HSM-001–004/024 |
| US2 and FR-001/005/006. Identify missing request, inadequate response or room delivery and keep the original unresolved budget. | HSM003-SYS-002 and HSM003-SW-004–006 | SYS-SR-HSM-005–010/012 and SWR-HSM-005–013/018 |
| US3 and FR-007/008/009/010/017. Preserve active danger across changes, qualify new positive evidence during failed storage and reconcile on restart. | HSM003-SYS-003 and HSM003-SW-007–009 | SYS-SR-HSM-011/013/014 and SWR-HSM-014–020/026 |
| US4 and FR-011/012/013/014/015. Show pending/current/retained evidence and notification outcomes, with read-only recovery. | HSM003-SYS-004 and HSM003-SW-010–012 | SYS-SR-HSM-015/016/018 and SWR-HSM-021–026 |

The [verification plan](verification.json) retains one case for each legacy story scenario. SC-001 and SC-009 use admission and product-neutral comparisons. SC-002/003/005 use controlled timing across the heating chain. SC-004 uses persistence and restart cases. SC-006/007 use operator evidence, incident history and zero-actuation cases. SC-008 requires an installation acceptance record. Existing R01–R13 and equipment-specific thermal allocations remain part of the normative architecture.
