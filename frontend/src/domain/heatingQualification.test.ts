import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { resolve } from 'node:path';
import test from 'node:test';
import { decodeHeatingQualification } from './heatingQualification.js';

const contract = JSON.parse(readFileSync(resolve('..', 'backend/tests/fixtures/heating/qualification_contract.json'), 'utf8'));

test('decodes saved review separately from draft or applied monitoring', () => {
  const raw = {
    schema_version: contract.qualification_schema_version,
    source: 'saved',
    systems: {
      Main: {
        profile: 'Fixture',
        policy_fingerprint: 'a'.repeat(64),
        status: 'evidence_reviewed',
        qualified: true,
        bindings: { 'rooms.Study.room_temperature': 'evidence_reviewed', 'rooms.Study.invalid role': 'evidence_reviewed' },
        rules: [{ key: 'R03', status: 'evidence_reviewed', required_roles: ['room_temperature'] }],
      },
    },
  };
  const original = structuredClone(raw);
  const decoded = decodeHeatingQualification(raw);
  assert.equal(decoded?.systems.Main.status, 'evidence_reviewed');
  assert.deepEqual(decoded?.systems.Main.bindings, { 'rooms.Study.room_temperature': 'evidence_reviewed' });
  assert.equal(Object.prototype.hasOwnProperty.call(decoded?.systems.Main, 'qualified'), false);
  assert.deepEqual(raw, original);
  assert.equal(decodeHeatingQualification({ ...raw, source: 'applied' }), undefined);
  raw.systems.Main.policy_fingerprint = 'wrong-policy';
  assert.equal(decodeHeatingQualification(raw)?.systems.Main.status, 'unknown');
});

test('enforces bounds and never interprets an unknown status as reviewed', () => {
  const systems = Object.fromEntries(Array.from({ length: 17 }, (_, index) => [`System${index}`, { status: true, qualified: true }]));
  const envelope = { schema_version: 1, source: 'saved', systems };
  const decoded = decodeHeatingQualification(envelope);
  assert.equal(Object.keys(decoded!.systems).length, 16);
  assert.equal(decoded!.truncated, true);
  assert.equal(decoded!.systems.System0.status, 'unknown');
  assert.equal(decodeHeatingQualification({ ...envelope, extra: 'ż'.repeat(32768) }), undefined);
});
