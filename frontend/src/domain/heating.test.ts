import assert from 'node:assert/strict';
import test from 'node:test';
import { getHeatingSystems, getRetainedHeatingEvidence } from './heating.js';
import { getFaults, type EntityMap } from './safety.js';

function fixture(state = 'degraded'): EntityMap {
  return {
    'sensor.safety_coverage_state': {
      entity_id: 'sensor.safety_coverage_state',
      state: 'PARTIAL',
      attributes: { runtime_id: 'fixture' },
    },
    'sensor.heating_system_main': {
      entity_id: 'sensor.heating_system_main',
      state,
      attributes: {
        schema_version: 2,
        runtime_id: 'fixture',
        friendly_name: 'Kotłownia',
        phase_label: 'Podgrzewanie CWU',
        coverage: 'partial',
        coverage_label: 'Częściowe pokrycie',
        inputs: [
          {
            role: 'flow_temperature',
            label: 'Temperatura zasilania',
            source_name: 'Kocioł',
            value_label: '35',
            quality_label: 'Wiek pomiaru niepotwierdzony',
          },
        ],
        rules: [{ label: 'Odpowiedź kotła', status: 'UNEVALUABLE', active: true, reasons: ['Brak świeżych danych'] }],
      },
    },
  } as EntityMap;
}

test('heating uses presentation labels and retains active faults when unevaluable', () => {
  const view = getHeatingSystems(fixture())[0];
  assert.equal(view.name, 'Kotłownia');
  assert.equal(view.inputs[0].name, 'Temperatura zasilania');
  assert.equal(view.rules[0].active, true);
  assert.equal(view.rules[0].status, 'UNEVALUABLE');
});

test('unavailable heating cannot display retained observations as current', () => {
  const view = getHeatingSystems(fixture('unavailable'))[0];
  assert.equal(view.available, false);
  assert.equal(view.phase, 'Brak bieżących danych');
  assert.equal(view.inputs[0].value, 'Brak bieżących danych');
  assert.equal(view.rules[0].active, true);
});

test('connection loss preserves active faults while invalidating current presentation', () => {
  const view = getHeatingSystems(fixture(), false)[0];
  assert.equal(view.available, false);
  assert.equal(view.inputs[0].value, 'Brak bieżących danych');
  assert.equal(view.rules[0].active, true);
});

test('missing heating and malformed attributes never imply a healthy installation', () => {
  assert.deepEqual(getHeatingSystems({}), []);
  const entities = fixture();
  entities['sensor.heating_system_main'].attributes = {};
  assert.equal(getHeatingSystems(entities)[0].available, false);
});

test('a different boot invalidates current readings without hiding an active fault', () => {
  const entities = fixture();
  entities['sensor.external_source_selection'] = {
    entity_id: 'sensor.external_source_selection',
    state: 'unknown',
    attributes: { runtime_id: 'new-boot' },
  } as EntityMap[string];
  const view = getHeatingSystems(entities)[0];
  assert.equal(view.available, false);
  assert.equal(view.rules[0].active, true);
});

test('removed-system danger survives on its fault projection without a current heating card', () => {
  const incident = '00112233-4455-6677-8899-aabbccddeeff';
  const entities: EntityMap = {
    'sensor.safety_coverage_state': { state: 'UNKNOWN', attributes: { runtime_id: 'current' } },
    'sensor.fault_heatingnoresponse': {
      state: 'UNEVALUABLE',
      attributes: {
        fault_id: 'HeatingNoResponse',
        runtime_id: 'current',
        active: true,
        category: 'H',
        retained_assertions: [
          { fault_id: 'HeatingNoResponse', incident_id: incident, installation: 'Removed', room: 'Study' },
          { fault_id: 'HeatingNoResponse', incident_id: '<malformed>', installation: 'Removed' },
        ],
      },
    },
  };
  assert.equal(getHeatingSystems(entities).length, 0);
  assert.equal(getFaults(entities)[0].active, true);
  assert.equal(getFaults(entities)[0].retainedHeating?.length, 1);
  assert.equal(getRetainedHeatingEvidence(entities, true).incidents[0].incidentId, incident);
  assert.equal(getRetainedHeatingEvidence(entities, false).incidents[0].cached, true);
});
