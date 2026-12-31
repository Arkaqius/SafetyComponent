# Owner and adapter contracts

The [requirements](../requirements.sdoc) define limits and observable effects. Preserve public MQTT topics, discovery identity, entity identifiers, state codes and configuration keys.

| Boundary | Contract |
| --- | --- |
| Provider and aperture | Use fresh, applicable hazard evidence and a known-open aperture. Weather deadline starts at later availability. Immediate official warnings preserve the door qualification exception and still require weather persistence. |
| Detector and storage | Preserve provenance. Restore unresolved owner records before initial publication. The 4096-record/1 MiB checkpoint is atomic. An enqueue or obsolete acknowledgement grants no recovery. |
| Fault and service | Admit each eligible consumer once in incident order. AppDaemon background callbacks carry completion envelopes. Explicit Boolean success establishes HA acceptance. Physical outcome requires its existing verification. |
| Dispatcher | Bound pending intents to 1024 records and 4 MiB, 64 KiB per payload, with 64 process credits and reserved MQTT, local-output and recovery lanes. Keep unresolved leases across reload. Drain at most 64 completion records of at most 4 KiB per tick, at least once per second within the scheduling budget. |
| MQTT and UI | Publish discovery before attributes/state. Online follows the startup barrier and the offline fence follows handed-off work. Pending projection is bounded to 4096 groups and 8 MiB, 256 KiB per group. UI distinguishes retained danger, source health, restriction and persistence uncertainty, with EN/PL/DE runtime meaning. |
| Lifecycle and commands | Declare inputs explicitly. Stale generations cannot mutate state. Simulation has zero effects. Immediately before authorized dispatch recheck consent, incident, restrictions and exact durability. |
