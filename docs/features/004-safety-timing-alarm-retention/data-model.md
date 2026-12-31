# Feature 004 data model

| Record | Identity and validation | Transition |
| --- | --- | --- |
| Weather episode | Provider, hazard and opening with source validity and monotonic onsets | Pending until continuous qualification. SET carries the absolute response deadline. Interrupted pending evidence resets qualification. |
| Indoor evidence and clear candidate | Detector, original binding/profile, incident, source ordering, receiver session and current token | The accepted edge starts a new interval. Interruption invalidates the candidate. Expiry rechecks evidence and durability. |
| Indoor checkpoint and restriction | Owner generation, clean/dirty state, retained contributors, independent gas latch | Restore before first publication. CLEAR and gas release each require exact applicable acknowledgement. |
| Applied detector inventory | Explicit validated installation inventory revision, with detector keys and exact binding fingerprints, including disabled detectors | Initialize the migration baseline without retirement. An applied transition removing a prior key identifies the previous binding for retirement. A reused key or changed profile alone is not removal. |
| Detector retirement | Original binding, incident and health contribution identities, applied configuration generation and retirement reason | Atomically commit with inventory. Exclude its alarm, detector fault and gas-inhibition contributions after acknowledgement. Keep proof until every older restorable frame has been durably reconciled and stale writers are fenced. Keep operator history in the existing bounded history. |
| Fault transition and delivery | Runtime, incident, transition revision, target and deadline | Commit then admit isolated consumers. Capture completion and deadline verdict separately. |
| Service lease and completion | Resource, generation, operation and completion credit | Reserve before handoff. Deadline expiry retains the lease. Completion releases its own resource and can affect only its current owner. |
| MQTT projection and snapshot | Desired and accepted revisions by entity group. One in-flight and one pending snapshot per writer. | Coalesce coherent unsent work. Exact completion advances the accepted or durable revision. |
| Registration | Explicit input, cancellation kind and handle, owner and generation | Start registers declared inputs. Stop invalidates the generation and cancels owned work. Shared resources keep a single parent owner. |
