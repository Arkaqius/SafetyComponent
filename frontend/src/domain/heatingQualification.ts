const statuses = ['diagnostic_only', 'evidence_reviewed', 'evidence_missing', 'invalid', 'excluded'] as const;
export type HeatingReadiness = (typeof statuses)[number] | 'unknown';

export interface SavedHeatingRule {
  key: string;
  status: HeatingReadiness;
  requiredRoles: string[];
}

export interface SavedHeatingSystem {
  profile?: string;
  policyFingerprint?: string;
  status: HeatingReadiness;
  rules: SavedHeatingRule[];
  bindings: Record<string, HeatingReadiness>;
}

export interface SavedHeatingQualification {
  source: 'saved';
  componentEnabled?: boolean;
  systems: Record<string, SavedHeatingSystem>;
  truncated: boolean;
}

function object(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}

function readiness(value: unknown, policyKnown: boolean): HeatingReadiness {
  const status = statuses.find(status => status === value) ?? 'unknown';
  return status === 'evidence_reviewed' && !policyKnown ? 'unknown' : status;
}

export function decodeHeatingQualification(value: unknown): SavedHeatingQualification | undefined {
  const envelope = object(value);
  if (envelope.schema_version !== 1 || envelope.source !== 'saved') return undefined;
  if (new TextEncoder().encode(JSON.stringify(envelope)).length > 64 * 1024) return undefined;

  const systems: Record<string, SavedHeatingSystem> = {};
  const entries = Object.entries(object(envelope.systems));
  let truncated = envelope.truncated === true || entries.length > 16;
  for (const [key, raw] of entries.slice(0, 16)) {
    if (!/^[A-Za-z][A-Za-z0-9]{0,127}$/.test(key) || key === 'constructor') continue;
    const system = object(raw);
    const profile = typeof system.profile === 'string' && system.profile.length <= 128 ? system.profile : undefined;
    const policyFingerprint =
      typeof system.policy_fingerprint === 'string' && /^[a-f0-9]{64}$/.test(system.policy_fingerprint)
        ? system.policy_fingerprint
        : undefined;
    const policyKnown = Boolean(profile && policyFingerprint);
    const rules = new Map<string, SavedHeatingRule>();
    truncated ||= Array.isArray(system.rules) && system.rules.length > 13;
    for (const rawRule of Array.isArray(system.rules) ? system.rules.slice(0, 13) : []) {
      const rule = object(rawRule);
      if (typeof rule.key !== 'string' || !/^R(?:0[1-9]|1[0-3])$/.test(rule.key) || rules.has(rule.key)) continue;
      const requiredRoles = Array.isArray(rule.required_roles)
        ? rule.required_roles.slice(0, 16).filter((role): role is string => typeof role === 'string' && /^[a-z_]{1,64}$/.test(role))
        : [];
      rules.set(rule.key, { key: rule.key, status: readiness(rule.status, policyKnown), requiredRoles });
    }
    const bindingEntries = Object.entries(object(system.bindings));
    truncated ||= bindingEntries.length > 192;
    const bindings = Object.fromEntries(
      bindingEntries
        .slice(0, 192)
        .filter(([role]) => /^(?:rooms\.[A-Za-z][A-Za-z0-9]{0,127}\.)?[a-z_]{1,64}$/.test(role))
        .map(([role, status]) => [role, readiness(status, policyKnown)])
    );
    systems[key] = {
      profile,
      policyFingerprint,
      status: readiness(system.status, policyKnown),
      rules: [...rules.values()],
      bindings,
    };
  }
  return {
    source: 'saved',
    componentEnabled: typeof envelope.component_enabled === 'boolean' ? envelope.component_enabled : undefined,
    systems,
    truncated,
  };
}
