# Beads graph revision for detector removal

The approved specification at `4ef8ab2` changes the expected outcome of applied detector removal. The previous graph and evidence remain the history of the original scope.

| Existing task | Revised allocation |
| --- | --- |
| T079 `sc-sk0f76f233edcf2b517933` | Preserve accepted weather outcome and commit `3e7fe31`. |
| T080 `sc-skd388cc2062cde0e4831d` | Preserve accepted authoritative physical recovery outcome and commit `27aeb6f`. |
| T081 `sc-sk712387b602ea111a8b7e` | Preserve its existing identity, description, fingerprint, open acceptance and T080 prerequisite. The retention checks for loss of source, disable, rebind, uncertainty, localization and payload limits still apply. The old expectation of retention after valid detector removal is superseded by T085. Add T085 as a direct prerequisite and link its evidence when verifying T081. Commit `a58502f` remains evidence for retained-source labeling. |
| T082–T084 | Preserve identities, descriptions, fingerprints and all existing dependencies. T083 and final regression still wait for T081 as originally registered. |
| T085 | New outcome for durable removal, first-publication reconciliation and operator review. It depends on the accepted T080 and covers F004-V-STK-003, F004-V-SYS-003–005, F004-V-SW-009–011, F004-V-SW-013 and F004-V-SW-024–028. Group implementation and regression evidence together. |

After human plan approval, republish the six existing modern task descriptions and their dependencies with T081's additional edge and the new T085. The registrar preserves the 75 closed historical bindings. Check the published graph and confirm the only new issue is T085 and the only new direct prerequisites are T085 → T080 and T081 → T085. Preserve prior operator verdicts and keep changed retirement acceptance open until verified under this revision.
