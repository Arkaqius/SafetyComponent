# Feature Specification: Safety Timing and Indoor Alarm Retention

**Feature Branch**: `feature/004-requirements-adoption`

**Created**: 2026-11-14

**Status**: Detector removal revision awaiting human specification review

**Updated**: 2026-12-31

**Input**: Plan feature 004 to reconcile external weather timing with the SYS
120-second requirement and protect indoor alarms against historical clear evidence
and loss of monitoring. Apply explicit detector removal to its active contributions.
Include the backend architecture fixes for shared mechanism lifecycle, explicit
monitored inputs and isolation between alarm processing, recovery, notifications
and diagnostic publication.

## Clarifications

### Session 2026-11-15

- Q: Does 120 seconds mean total warning response or confirmation alone?
  A: Total to warning, preserving SYS. Confirmation must leave room for dispatch,
  scheduling, decision and notification.

### Session 2026-11-16

- Q: What establishes Home Assistant service acceptance?
  A: Only a completed envelope with Boolean `success: true`. Bare `None` is
  uncertain; an accepted envelope may contain `result: null`.

## User Scenarios & Testing

### User Story 1 - Receive weather warnings within the agreed budget (Priority: P1)

An operator receives timely, consistently qualified weather-exposure warnings
from configured model and authoritative sources.

**Why this priority**: A configured confirmation interval cannot conceal failure
to meet the applicable system response requirement.

**Independent Test**: Drive a deterministic source -> qualification -> opening
correlation -> fault -> notification-submission flow at timing boundaries.

**Acceptance Scenarios**:

1. **Given** usable applicable weather evidence and a qualifying open aperture,
   **When** the agreed response boundary is reached, **Then** the bounded decision
   and notification outcome satisfies the approved SYS allocation.
2. **Given** repeated model/official observations or source failure, **When** the
   qualification interval is evaluated, **Then** fresh continuity, interruption
   reset, authoritative validity and positive-clear rules remain effective.
3. **Given** an invalid timing combination, **When** configuration is validated,
   **Then** it is rejected with the affected budget/stage identified rather than
   silently weakening the system deadline.

### User Story 2 - Clear alarms only from new authoritative evidence (Priority: P1)

Residents retain a smoke, gas, CO or leak alarm until an approved current-source
clear contract has been continuously observed for its complete recovery interval.

**Why this priority**: Cached historical off states are not recovery evidence.

**Independent Test**: Assert a fresh alarm, then present an older off snapshot,
replayed event and interrupted recovery before a valid current clear sequence.

**Acceptance Scenarios**:

1. **Given** a fresh alarm, **When** an off snapshot predating the alarm is read,
   **Then** no clear qualification or HEAL is authorized.
2. **Given** an accepted authoritative current clear transition, **When** the
   validated interval elapses without a gap/alarm/session discontinuity, **Then**
   positive recovery is eligible; previous cached age or downtime contributes zero.
3. **Given** a clear in progress, **When** reconnect, test/hush, unavailable input,
   source-order uncertainty or a new alarm occurs, **Then** qualification is
   invalidated and obsolete callbacks cannot clear the active incident.

### User Story 3 - Retire alarm, fault and gas inhibition on detector removal (Priority: P1)

When an operator removes a detector from the applied configuration, its
contributions to the active alarm, detector fault and gas switching inhibition
shall be retired. A detector that is unavailable, disabled or rebound remains
subject to the retained alarm rules.

**Why this priority**: Removed equipment shall stop contributing to the active
view, while the operator can still identify unmonitored coverage and other
active hazards or restrictions.

**Independent Test**: Persist an alarm, detector health fault and gas inhibition.
Apply a configuration that removes that detector and inspect the first
fault/global output after restart. Compare with disabling or losing contact
with the same detector.

**Acceptance Scenarios**:

1. **Given** a gas detector with an alarm, a detector fault and gas inhibition,
   **When** an authorized configuration revision removes its binding and the
   change is durably applied, **Then** none of those contributions remains in
   the active view. Other contributors remain independent. History records the
   configuration removal without a hazard-clear notification or an output command.
2. **Given** an absent source, a disabled component or a replacement under the
   same detector key, **When** supervision resumes, **Then** unresolved danger
   and restrictions remain unless an authorized removal of their binding was
   durably applied. A replacement has its own recovery authority.
3. **Given** missing/corrupt state with active journal evidence, **When** startup
   reconciles, **Then** explicit unknown danger and persistence uncertainty replace
   a fabricated healthy state without replaying commands or notifications.

### User Story 4 - Receive warnings despite an independent delivery failure (Priority: P1)

Residents retain alarm protection and available response guidance when diagnostic
publication or one notification channel fails or takes too long.

**Why this priority**: An independent display or delivery failure must not conceal
danger or prevent another available warning path.

**Independent Test**: Inject publication failure, a failing response consumer and
a stalled notification target during a fresh alarm; observe the remaining paths.

**Acceptance Scenarios**:

1. **Given** a qualified alarm, **When** diagnostic publication fails, **Then**
   activation remains committed and notification/recovery handling is admitted
   without waiting for publication repair; publication failure remains observable.
2. **Given** multiple notification targets and recovery guidance, **When** one
   target stalls, **Then** independent targets and recovery processing continue
   within their applicable allocations without granting new execution permission.
3. **Given** multiple response consumers, **When** one fails, **Then** the remaining
   eligible consumers still receive the event, with failure reported separately
   and no duplicate logical response or false successful delivery.

### User Story 5 - Preserve consistent monitoring across lifecycle changes (Priority: P2)

Operators receive consistent monitoring when mechanisms are started, disabled,
stopped or restarted, without duplicate listeners or actions from an old runtime.

**Why this priority**: Infrastructure differences must not change the meaning of
an alarm or allow a previous monitoring session to act after shutdown.

**Independent Test**: Exercise lifecycle transitions for temperature, doors,
entity health, heating, indoor alarms and external hazards with delayed callbacks.

**Acceptance Scenarios**:

1. **Given** a monitoring mechanism, **When** start/stop is repeated, **Then** each
   configured input has only its intended subscriptions, stop is idempotent and
   callbacks from the stopped session cannot alter state or trigger responses.
2. **Given** a disabled mechanism with active danger, **When** a late callback or
   timer fires, **Then** no new qualification, clear or action is authorized;
   existing danger and restrictions remain until their valid resolution.
3. **Given** descriptive location and policy text alongside configured inputs,
   **When** monitoring starts, **Then** only explicitly declared inputs are observed;
   changing display text does not add or change monitored entities.

### Edge Cases

- Initial state read versus a current source transition; attribute-only updates.
- Old/future/regressing timestamps, repeated sequence and unknown source epoch.
- Off at startup after an earlier alarm; source/receiver restart during recovery.
- Alarm -> test/hush -> off and profile-specific permissible clear transitions.
- Device/source loss while HA retains an off value; unproven heartbeat semantics.
- Confirmed detector removal, a staged or failed configuration edit, and reuse of
  the same key for replacement equipment. Disable, source loss and a profile
  change do not establish detector removal.
- Persistence failure during SET or CLEAR, corrupt/oversized state and late callbacks.
- Simultaneous gas, CO, smoke, leak and weather events; multiple contributors.
- Diagnostic publication failure before and after activation; one consumer throws.
- A stalled notification target alongside a healthy target; bounded overload and
  obsolete transport completion after an incident or runtime changes.
- Repeated start/stop, stop during evaluation, late listeners/timers and disable
  during recovery; descriptive text that resembles an entity identifier.

## Requirements and allocation

[Feature requirements](requirements.sdoc) define the normative obligations for
review. The original FR and SC statements below preserve the scenario and
acceptance references. Story numbers correspond to the final three digits of
the stakeholder UIDs. Numeric ranges are inclusive and retain the prefix of
the first identifier. The global references identify the governing
[HARA](../../sys/SafetyConcept%20-%20HARA.sdoc),
[system](../../sys/SafetyConcept%20-%20SYS.sdoc) and
[software](../../sys/SafetyComponent%20-%20SSRD.sdoc) requirements.

| Story and legacy coverage | Feature allocation | Global references |
| --- | --- | --- |
| F004-STK-001 · FR-001–003 · SC-001 | F004-SYS-001 → F004-SW-001–003 | SG-011, SG-017, SG-018 · SYS-SR-EXT-010, SYS-SR-EXT-041, SYS-SR-EXT-051 · SWR-EXT-004, SWR-EXT-006 |
| F004-STK-002 · FR-004–007, FR-012 · SC-002–003 | F004-SYS-002 → F004-SW-004–007, F004-SW-012, F004-SW-029 | SG-006–009 · SYS-SR-IEHM-010, SYS-SR-LEAK-002 · SWR-IEHM-014, SWR-IEHM-018, SWR-LEAK-003 |
| F004-STK-003 · FR-008–012 · SC-004–005 | F004-SYS-003–004 → F004-SW-008–012, F004-SW-024–028, F004-SW-039 | SG-006–009 · SYS-SR-IEHM-010–011, SYS-SR-IEHM-013, SYS-SR-IEHM-017, SYS-SR-LEAK-001 · SWR-IEHM-007, SWR-IEHM-013–014, SWR-IEHM-017, SWR-IEHM-022, SWR-LEAK-002 |
| F004-STK-003–004 · FR-013 · SC-004–005 | F004-SYS-005 → F004-SW-013, F004-SW-030–031, F004-SW-041 | SG-006–009 · SYS-SR-IEHM-014–016, SYS-SR-IEHM-019, SYS-SR-LEAK-003 · SWR-IEHM-019, SWR-IEHM-023, SWR-LEAK-004 |
| F004-STK-004 · FR-016–017 · SC-007 | F004-SYS-006 → F004-SW-016–017, F004-SW-036 | SYS-SR-IEHM-020 · SWR-FLT-026–027, SWR-MQTT-007 |
| F004-STK-004 · FR-018 · SC-008 | F004-SYS-007 → F004-SW-018, F004-SW-032–038 | SYS-SR-IEHM-020 · SWR-NOT-012, SWR-NOT-017 |
| F004-STK-005 · FR-019–022 · SC-009–010 | F004-SYS-008 → F004-SW-019–022, F004-SW-040–042 | SWR-SM-001–006 |
| F004-STK-001–005 · FR-014–015, FR-023 · SC-006, SC-010 | F004-SYS-009 → F004-SW-014–015, F004-SW-023, F004-SW-038–040 | SYS-SR-REC-007 · SWR-IEHM-025, SWR-SM-001, SWR-SM-004, SWR-FLT-026 |

### Interpretation for review

- FR-001 measures the entire response. The default allocation is
  5 + max(75, 60) + 9 + 1 + 30 = 120 seconds. Success requires confirmed Home
  Assistant acceptance by the deadline. Device receipt is outside this timing
  measurement. A late acceptance retains the recorded deadline failure.
- FR-012 separates durable alarm recovery from release of gas inhibition.
  Applied removal retires only the named detector's contribution. A dry leak
  observation cannot release a gas restriction. Other contributors or unknown
  history can still require inhibition.
- FR-018 distinguishes queue admission from confirmed service completion.
  FR-023 keeps the final authorization check at dispatch. The shared lifecycle
  covers heating infrastructure while thermal policy stays with feature 003.

### Functional Requirements

- **FR-001**: Weather warning response shall complete within 120 seconds total
  from usable applicable input with the relevant aperture observed open. The
  allocation shall include dispatch, parallel hazard/opening qualification,
  decision and notification; the confirmation interval shall not consume the
  whole response budget.
- **FR-002**: Weather qualification shall preserve fresh source continuity,
  authoritative validity, stable identifiers, aperture conditions and no false
  clear during stale/failed input. Indoor alarm timing shall remain independent.
- **FR-003**: Timing validation shall account for acquisition/dispatch, qualification,
  decision and notification allowance, with deterministic boundary acceptance.
- **FR-004**: Historical, initial, retained, replayed, attribute-only or unordered
  clear observations shall not establish authoritative recovery.
- **FR-005**: An accepted clear shall start a new monotonic recovery interval in
  the current verified source/session contract; the complete configured interval
  shall be newly observed. Cached age and downtime shall contribute no duration.
- **FR-006**: Source order/epoch and clear watermarks shall be established only from
  a reviewed producer/profile contract. Local receipt/session identity shall not
  be misrepresented as original measurement time or a producer epoch.
- **FR-007**: Clear eligibility shall reset on alarm, test/hush, unavailability,
  unconfirmed source continuity, reconnect or ordering uncertainty. Old callbacks
  shall be rejected by current session/incident/qualification identity.
- **FR-008**: Current positive smoke/gas/CO/leak alarm evidence shall remain effective
  independently of failed clear qualification or storage; existing severities and
  hazard-specific guidance shall remain separate.
- **FR-009**: An authorized, validated configuration that removes a detector
  binding shall retire that binding's alarm, detector fault and gas inhibition
  once the retirement is durable. Disable, source loss and rebinding shall
  preserve unresolved state.
- **FR-010**: Owner-level restoration shall reconcile retained assertions before
  initial fault/global publication even when no indoor component is instantiated.
- **FR-011**: Bounded atomic state shall preserve unresolved orphan records and
  authoritative clear ordering; corrupt/missing state with active journal evidence
  shall expose unknown active danger and a distinct persistence diagnostic.
  History uncertainty alone shall not create active smoke/gas/CO/leak incidents
  or an unconfigured hazard channel. A successful current write shall be reported
  independently of unverified historical continuity; gas restrictions remain
  independent of current alarm activation.
- **FR-012**: Positive recovery and ordinary gas-inhibition release shall require
  their own validated evidence and durable commit. Applied detector removal
  retires only that detector's inhibition and does not authorize an output
  command, physical clearance or release of any other restriction.
- **FR-013**: Operator surfaces shall distinguish current/retained/unverified alarm,
  recovery wait, source-quality loss and persistence uncertainty with Polish UI and
  equivalent EN/PL/DE runtime labels.
- **FR-014**: Restart/reconnect shall not replay timers, proposals, consent,
  notification commands or household actuator operations.
- **FR-015**: The feature shall preserve independent heating/C-TEMP/provider
  behavior and stable fault/entity/topic/state identities; it shall add no actuator
  control, general indoor AQ engine or unrelated HARA functionality.
- **FR-016**: Qualified fault activation and admission to notification/recovery
  handling shall not depend on successful diagnostic publication. A publication
  failure shall remain observable without suppressing danger or fabricating clear.
- **FR-017**: Failure of one response consumer shall not prevent delivery to other
  eligible consumers; logical event order and incident identity shall be preserved
  and retries shall not duplicate logical fault transitions or authorized actions.
- **FR-018**: A slow, failed or unavailable notification target shall not delay
  fault processing, recovery policy or another independent delivery adapter beyond
  their existing timing allocations. Queueing and overload shall be bounded and
  explicitly reported; elapsed deadlines shall not become successful delivery.
- **FR-019**: All six installed safety-component families shall use the shared
  SafetyMechanism lifecycle contract for start, enable/disable, stop, ownership of
  subscriptions/timers and rejection of callbacks from obsolete sessions.
- **FR-020**: Disabling or stopping evaluation shall cancel pending qualification
  and prevent obsolete results from changing safety state, while preserving active
  assertions and independent restrictions. Repeated stop shall be harmless.
- **FR-021**: Mechanisms shall monitor only explicitly declared entity inputs;
  descriptive text, location and policy values shall not implicitly create inputs.
- **FR-022**: Shared execution shall distinguish valid positive, valid negative,
  unevaluable, inhibited and disabled outcomes, with consistent error reporting;
  unknown/failed execution shall never be converted into negative clear evidence.
- **FR-023**: Shared infrastructure shall preserve component-specific assertion,
  recovery and timing rules without adding a generic alarm debounce or granting
  new actuator permission. Fault aggregation, recovery authorization, notification
  delivery and diagnostic publication shall retain separate responsibilities.

### Key Entities

- Weather response allocation and qualified hazard/opening episode.
- Profile-defined observation authority, source order and receiver continuity.
- Newly observed clear qualification with monotonic onset and callback token.
- Retained indoor assertion, incident cause, clear watermark and gas inhibition.
- Bounded owner checkpoint and applied current/retained diagnostic projection.
- Shared monitoring lifecycle, explicit input binding and session-owned callback.
- Qualified fault event, independent response consumer and delivery outcome.

## Success Criteria

- **SC-001**: Every weather timing boundary test satisfies the approved allocation
  without hidden uncounted stages or a changed SYS requirement by implication.
- **SC-002**: No historical/replayed/off-at-startup case clears a current alarm.
- **SC-003**: A default 30-second clear interval receives 30 seconds of new qualified
  observation; its final boundary and all interruption cases behave deterministically.
- **SC-004**: First publication after durable detector removal excludes the
  removed detector's active alarm, detector fault and gas inhibition. Restart,
  disable, rebind, incomplete configuration and failed retirement preserve
  unresolved contributions. Older records do not reactivate retired ones.
- **SC-005**: Failed/missing/corrupt persistence never manufactures clear or release;
  genuine positive alarm evidence and uncertainty remain visible.
- **SC-006**: All local acceptance flows issue zero household actuator commands,
  preserve unrelated faults and do not replay historical notification commands.
- **SC-007**: In every diagnostic-publication and response-consumer fault-injection
  case, committed danger remains active, all independent eligible consumers receive
  the event, and no logical transition or authorized action is duplicated.
- **SC-008**: With one stalled notification target, healthy targets and recovery
  processing meet their existing allocated deadlines; failure/overload is visible
  and no stalled attempt is reported as successful delivery.
- **SC-009**: For all six component families, repeated lifecycle operations leave
  no owned subscriptions or qualification timers after stop, obsolete callbacks
  produce zero state/action changes, and metadata-only edits add zero inputs.
- **SC-010**: Every shared execution failure/unevaluable case preserves prior
  active danger; all existing positive-alarm and domain timing requirements remain
  satisfied without additional debounce from infrastructure reuse.

## Assumptions and Boundaries

- Producer semantics require evidence; absent trustworthy clear ordering/continuity
  leaves the incident unverified and active rather than inventing a clear.
- HARA goals and SG-006/007/008 alarm latency are not relaxed to fix recovery.
- Heating changes belong to feature 003. Broader HARA gaps remain separately scoped.
- Shared lifecycle corrections include heating infrastructure integration but do
  not expand the thermal functionality of feature 003. Domain evaluation may use
  distinct scheduling strategies under the same lifecycle and outcome contract.
- Current recovery permissions, service allowlists and confirmation semantics
  remain unchanged. Notification acceptance requires an explicit successful
  completion envelope. Independent processing does not grant permission to
  ignore output restrictions or execute a recovery command.
- This specification/plan does not authorize implementation, live detector tests,
  private configuration application or deployment.
