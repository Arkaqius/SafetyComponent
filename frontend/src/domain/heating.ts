import { friendlyEntityName, type EntityMap } from './safety.js';
import { decodeRetainedHeatingRows, isHeatingFaultId, type RetainedHeatingIncident } from './heatingRetained.js';

const coverageStates = new Set(['unavailable', 'partial', 'qualified']);

export interface HeatingInputView {
  name: string;
  sourceName: string;
  value: string;
  temperatureCelsius?: number;
  quality: string;
  ageSeconds?: number;
}

export interface HeatingRuleView {
  name: string;
  status: string;
  admission?: string;
  active: boolean;
  informational: boolean;
  reasons: string[];
  contributors: HeatingContributorView[];
  omitted: number;
}

export interface HeatingContributorView {
  id: string;
  faultId?: string;
  incidentId?: string;
  room?: string;
  reason?: string;
  measured?: number;
  target?: number;
  originalTarget?: number;
  elapsed?: number;
  remaining?: number;
}

export interface HeatingSystemView {
  entityId: string;
  name: string;
  phase: string;
  coverage: string;
  available: boolean;
  health: string;
  paths: Record<string, string>;
  omittedInputs: number;
  inputs: HeatingInputView[];
  rules: HeatingRuleView[];
}

function record(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function text(value: unknown, fallback: string): string {
  return typeof value === 'string' && value.trim() ? value : fallback;
}

function rows(value: unknown, limit: number): Record<string, unknown>[] {
  return Array.isArray(value) ? value.slice(0, limit).map(record) : [];
}

function optionalText(value: unknown): string | undefined {
  return typeof value === 'string' && value.trim() ? value.slice(0, 256) : undefined;
}

function finiteNumber(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined;
}

function age(value: unknown): number | undefined {
  const parsed = finiteNumber(value);
  return parsed !== undefined && parsed >= 0 ? parsed : undefined;
}

export function getRetainedHeatingEvidence(entities: EntityMap, connected: boolean) {
  const coverage = entities['sensor.safety_coverage_state']?.attributes;
  const runtime = coverage?.runtime_id;
  const boot = entities['sensor.safetysystem_state']?.attributes.runtime_id;
  const launch = entities['sensor.external_source_selection']?.attributes.runtime_id;
  const current = connected && !!runtime && (!boot || boot === runtime) && (!launch || launch === runtime);
  const unique = new Map<string, RetainedHeatingIncident & { cached: boolean }>();
  const add = (items: RetainedHeatingIncident[], cached: boolean) => {
    for (const incident of items) {
      const { faultId, incidentId, installation, room } = incident;
      const key = `${faultId}/${incidentId}/${installation}/${room ?? ''}`;
      if ((!unique.has(key) && unique.size < 32) || (unique.get(key)?.cached && !cached)) {
        unique.set(key, { ...incident, cached });
      }
    }
  };
  add(decodeRetainedHeatingRows(coverage?.retained_heating_assertions), !current);
  let unknown = coverage?.retained_heating_unknown === true;
  let unknownCached = unknown && !current;
  for (const [id, entity] of Object.entries(entities)) {
    const { fault_id: faultId, retained_assertions: assertions, retained_hazard_unknown: hazardUnknown } = entity.attributes;
    if (!id.startsWith('sensor.fault_') || !isHeatingFaultId(faultId)) continue;
    const cached = !current || entity.attributes.runtime_id !== runtime;
    add(decodeRetainedHeatingRows(assertions, faultId), cached);
    if (hazardUnknown === true) {
      unknownCached = unknown ? unknownCached && cached : cached;
      unknown = true;
    }
  }
  const total = age(coverage?.retained_heating_assertion_count);
  const omitted = total === undefined ? 0 : Math.max(0, Math.floor(total) - unique.size);
  return { incidents: [...unique.values()], unknown, unknownCached, omitted };
}

export function getHeatingSystems(entities: EntityMap, connected = true): HeatingSystemView[] {
  const runtime = optionalText(entities['sensor.safety_coverage_state']?.attributes?.runtime_id);
  const boot = optionalText(entities['sensor.external_source_selection']?.attributes?.runtime_id);
  const systemBoot = optionalText(entities['sensor.safetysystem_state']?.attributes.runtime_id);
  return Object.entries(entities)
    .filter(([id]) => id.startsWith('sensor.heating_system_'))
    .map(([entityId, entity]) => {
      const attrs = entity.attributes;
      const available =
        connected &&
        !!runtime &&
        (!boot || boot === runtime) &&
        (!systemBoot || systemBoot === runtime) &&
        attrs.schema_version === 2 &&
        attrs.runtime_id === runtime &&
        entity.state !== 'unavailable' &&
        entity.state !== 'unknown' &&
        typeof attrs.coverage === 'string' &&
        coverageStates.has(attrs.coverage) &&
        typeof attrs.coverage_label === 'string';
      return {
        entityId,
        name: typeof attrs.friendly_name === 'string' ? friendlyEntityName(entityId, entity) : 'Ogrzewanie',
        available,
        phase: available ? text(attrs.phase_label, 'Nieznana faza pracy') : 'Brak bieżących danych',
        coverage: available ? text(attrs.coverage_label, 'Niepotwierdzone pokrycie') : 'Niepotwierdzone pokrycie',
        health: available ? text(attrs.state_label, 'Stan monitoringu niepotwierdzony') : 'Stan monitoringu niepotwierdzony',
        paths: available
          ? Object.fromEntries(
              Object.entries(record(attrs.coverage_paths))
                .slice(0, 8)
                .filter((entry): entry is [string, string] => typeof entry[1] === 'string')
            )
          : {},
        omittedInputs: age(attrs.inputs_omitted) ?? 0,
        inputs: rows(attrs.inputs, 64).map(input => ({
          name: text(input.label, 'Wejście ogrzewania'),
          sourceName: text(input.source_name, 'Nieznane źródło'),
          value: available ? text(input.value_label, 'Brak danych') : 'Brak bieżących danych',
          temperatureCelsius: available && optionalText(input.value_label)?.endsWith(' °C') ? finiteNumber(input.value) : undefined,
          quality: available ? text(input.quality_label, 'Jakość niepotwierdzona') : 'Niedostępne',
          ageSeconds: available ? age(input.age_seconds) : undefined,
        })),
        rules: rows(attrs.rules, 13).map(rule => ({
          name: text(rule.label, 'Kontrola ogrzewania'),
          status: available ? text(rule.status, 'UNEVALUABLE') : 'UNEVALUABLE',
          admission: available ? optionalText(rule.admission) : undefined,
          active: rule.active === true,
          informational: rule.level === 4,
          reasons: !available
            ? ['Brak bieżących danych']
            : Array.isArray(rule.reasons)
              ? rule.reasons.slice(0, 32).filter((value): value is string => typeof value === 'string')
              : [],
          contributors: available
            ? rows(rule.contributors, 32).flatMap(contributor => {
                const id = optionalText(contributor.symptom_id);
                return id
                  ? [
                      {
                        id,
                        faultId: optionalText(contributor.fault_id),
                        incidentId: optionalText(contributor.incident_id),
                        room: optionalText(contributor.room),
                        reason: optionalText(contributor.reason),
                        measured: finiteNumber(contributor.measured_c),
                        target: finiteNumber(contributor.target_c),
                        originalTarget: finiteNumber(contributor.reference_target_c),
                        elapsed: age(contributor.elapsed_seconds),
                        remaining: age(contributor.remaining_seconds),
                      },
                    ]
                  : [];
              })
            : [],
          omitted: age(rule.contributors_omitted) ?? 0,
        })),
      };
    });
}
