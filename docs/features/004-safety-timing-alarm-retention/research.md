# Feature 004 design basis

- **F004-ADR-001** follows the SYS weather allocation and the existing external hazard decision path. The current timing suite exercises three source types and the 119/120/121 s acceptance boundary. The plan also requires both hazard/opening availability orders.
- **F004-ADR-002** builds on the indoor state store and recovery state machine. Existing fixture coverage includes failed SET, obsolete CLEAR, legacy orphans and loss of the process witness. Restore, UI projection and gas release require cross-component evidence.
- **F004-ADR-003** uses the existing dispatcher, MQTT projection and snapshot writer. Queue admission, completed acceptance and durable acknowledgement are distinct events. A separate worker per timeout would leave unresolved effects and unbounded resource use.
- **F004-ADR-004** uses the existing SafetyMechanism and component adapters. A generic debounce would change domain timing. A generation-scoped registration and explicit cancellation ownership preserve the existing policies.

The approved [specification](spec.md) and [requirements](requirements.sdoc) control discrepancies with historical plans. Qualification uses local fixtures and mocks. An AppDaemon adapter check uses the packaged supported release in a non-household harness.
