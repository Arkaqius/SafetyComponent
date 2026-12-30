# Qualifying heating input provenance

This guide explains how an input producer can satisfy the existing
[generic heating input contract](<Heating System Monitoring - Architecture.sdoc>).
It adds no runtime fields, controller adapters or automatic rule admission.
Use it before selecting a commissioned heating profile.

## Map the boiler to semantic signals

Under `installation.heating_systems.<installation>.inputs`, bind each role to
an HA `entity_id` and an optional `attribute`. For room-specific evidence, use
`rooms.<room>.inputs` for the room roles below. Without configured rooms,
the room roles are read from the installation inputs. The shared controller
request stays at installation scope. One installation represents the boiler
or heating circuit to which its observations apply.

The rule engine reads normalized values. Choose the source unit with `unit`
or provide it as the HA entity's `unit_of_measurement`. Use `value_map` for
enumerated states and `scale`/`offset` for documented numeric conversions
after unit normalization. R02 and R13 use the selected review profile's
manufacturer and model code tables.

| Role | Meaning | Normalized value | Scope | Consumer besides R01 |
| --- | --- | --- | --- | --- |
| `source_health` | Contact from the input producer | Boolean | Installation | Optional contact for R01 |
| `boiler_active` | Observed burner or heat-generator activity | Boolean | Circuit | R04–R10, R12, displayed phase |
| `boiler_state` | Explicit operating mode from the producer | Operating state | Circuit | Optional displayed phase |
| `dhw_active` | Domestic hot water operation | Boolean | Circuit | R04–R10, R12, displayed phase |
| `pump_active` | Observed pump state | Boolean | Circuit | R07–R10, displayed phase |
| `power_percent` | Observed burner load relative to its documented reference | % | Circuit | R08 if selected as the load source |
| `power_w` | Observed burner power | W | Circuit | R08 if selected as the load source |
| `flow_temperature` | Heating medium temperature on the supply side | °C | Circuit | R04–R06, R08, R10, R11 |
| `return_temperature` | Heating medium temperature on the return side | °C | Circuit | R08 |
| `requested_flow_temperature` | Controller's effective supply target | °C | Circuit | R04–R06 |
| `heat_request` | Controller request for central heating | Boolean | Circuit | R03–R06, R10, displayed phase |
| `heating_permitted` | Effective permission to heat this room | Boolean | Room | R03, R09 |
| `heat_delivery_active` | Observed evidence of a delivery attempt to this room | Boolean | Room | R09 |
| `room_inhibited` | Current room-specific inhibition | Boolean | Room | R09 if the profile requires mapped room inhibition |
| `device_status` | Current device code | Current clear/fault classification | Installation | R02 |
| `maintenance_status` | Current maintenance code | Current clear/maintenance classification | Installation | R13 |
| `inhibition_reason` | Controller reason for delaying central heating | `none`, `startup`, `anti_cycle` | Circuit | R04–R06, R08, R09 if the profile requires a mapped reason |
| `burner_starts_ch` | Cumulative central-heating starts | Count | Circuit | R12 |
| `burner_starts_dhw` | Cumulative domestic-hot-water starts | Count | Circuit | R12 |
| `room_temperature` | Observed room temperature | °C | Room | R03, R09 |
| `target_temperature` | Effective current room target | °C | Room | R03, R09 |

R01 supervises the configured component-owned inputs, including optional and
availability-only sources. R02–R13 require original timestamps on every
input selected by their policy. The compiler checks the evidence kind and
timing for the selected roles. Use `intent` for requests, targets, permission
and inhibition, `measurement` for observed operating values and
`contact` for a source heartbeat. A bound contact cannot admit a thermal
rule. Missing, stale or unmapped values leave the applicable rule without
current evidence, and an active incident still needs positive recovery.

Historical error values, integration-specific command services and raw
vendor mode numbers without a reviewed meaning have no role as current
fault or recovery evidence.

## Establish the meaning of each input

For each mapped role, record its physical meaning, source entity, unit, original
observation-time source, acquisition cadence and worst-case delivery delay.
Identify whether it is a measurement, intent or contact indication.

| Evidence | Qualified interpretation |
| --- | --- |
| Physical burner telemetry | Observed burner activity, with its documented CH/DHW scope |
| Reported pump status | The exact status represented by the device; flow or rotation requires corresponding evidence |
| Setpoint or command acknowledgement | Requested setting or command confirmation |
| Room valve feedback or measured heat-path response | Only the physically evidenced room-delivery capability |
| Historical fault record | Recorded past fault; never proof of a currently active fault |
| Source heartbeat | Source contact; never the age of every value in its cache |

Review native status-code meanings against the exact device/firmware evidence.
Operational waiting states, historical faults and maintenance requests have
different meanings. Preserve unknown codes as unknown. A field's friendly
name, supported UI range or apparent unit is not sufficient commissioning
evidence. In particular, distinguish an inter-start waiting period from an
actual minimum burner-on duration.

## Preserve original observation time

An aggregate publication can contain fields sampled at different times. Each
required role needs the original observation time of its own value. A producer
may reuse one timestamp only where the acquisition contract proves that those
fields belong to the same physical observation.

The producer must:

- Advance a field's observation time only after a new valid observation of that
  field, including an unchanged value observed again.
- Preserve the time when serializing or republishing cached values.
- Update only fields actually present and valid in a partial source response.
- Keep invalid values and missing timestamps explicitly unavailable; do not
  substitute zero, false or the current clock.
- Establish its clock after restart before emitting qualified UTC timestamps.
- Document acquisition/transport delay and ensure it fits the rule's timing
  allocation. Timestamping reception of proven live device telemetry requires
  evidence of its acquisition semantics and bounded delay; receiving a cached
  gateway response alone does not provide that evidence.

Neither Home Assistant `last_updated`/`last_reported`, an MQTT receive timestamp,
an aggregate sequence number nor a gateway uptime counter alone proves the
observation age of each field. A sequence may assist upstream replay detection;
the current SafetyComponent binding still requires a supported timestamp.

## Map timestamps through existing selectors

This fictional example selects only the packaged Diagnostic profile. It shows
how a producer can expose a temperature and its original time as separate HA
entities; it does not authorize thermal checks or supply operating limits.

```yaml
installation:
  heating_systems:
    Main:
      friendly_name: Heating system
      profile: Diagnostic
      inputs:
        flow_temperature:
          entity_id: sensor.example_flow_temperature
          unit: °C
          evidence_kind: measurement
          independence_group: example_boiler
          freshness: source_timestamp
          observed_at_entity_id: sensor.example_flow_observed_at
          max_age_seconds: 10
```

The same `flow_temperature` can come from an attribute of a gateway entity.
This second fictional installation supplies Fahrenheit, so the monitor converts
it to Celsius before evaluation.

```yaml
installation:
  heating_systems:
    Relay:
      friendly_name: Heating gateway
      profile: Diagnostic
      inputs:
        flow_temperature:
          entity_id: sensor.example_gateway_report
          attribute: supply_value
          unit: °F
          evidence_kind: measurement
          independence_group: example_gateway
          freshness: source_timestamp
          observed_at_attribute: supply_sample_time
          max_age_seconds: 10
```

The timestamp entity's state can be epoch seconds or a timezone-aware ISO
timestamp. Alternatively, `observed_at_attribute` selects a literal attribute
on the value entity, or on `observed_at_entity_id` when both selectors are set.
Select bounds from the actual source cadence and policy allocation; the example
age is not a recommended installation setting. Never create the timestamp by
stamping every HA state update with the current time.

## Verify before admission

| Scenario | Required evidence/result |
| --- | --- |
| New valid sample with unchanged value | Original observation time advances |
| Cached republish while the device stops reporting | Value time remains unchanged and eventually becomes stale |
| Partial device frame | Unobserved fields retain their previous times |
| Invalid observation | No numeric or boolean clear substitute |
| Source reboot or unsynchronized clock | Qualification remains unavailable until real observations and valid time return |
| Retained/replayed source snapshot | Does not gain a new observation time |
| One fresh field with another old field | Independent ages remain visible; incoherent inputs cannot qualify a rule |
| Physical condition recovers | Required positive observations qualify the configured recovery interval |

After source qualification, commission the policy using the
[R07..R12 contracts](<Heating Additional Rule Policies.md>) and the demand/output
contracts in the delivery guide. Hardware topology, native hysteresis, mode
priority, room inertia, narrow recovery bands and the complete response budget
must be justified separately. A working timestamp does not establish safe
temperature limits or independent room-delivery evidence.
