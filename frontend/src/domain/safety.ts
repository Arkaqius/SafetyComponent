import { EXTERNAL_CAPABILITIES, CATEGORY_LABELS, type ExternalCapability } from './providerConfiguration.js';
import { decodeRetainedHeatingRows, isHeatingFaultId, type RetainedHeatingIncident } from './heatingRetained.js';

export const HEALTH_ENTITY_ID = 'sensor.safety_app_health';
export const SYSTEM_STATE_ENTITY_ID = 'sensor.safetysystem_state';
export const FAULT_PREFIX = 'sensor.fault_';
export const RECOVERY_PREFIX = 'sensor.recovery_';
export const SAFETY_DOOR_PREFIX = 'sensor.safety_door_';
export const EXTERNAL_HAZARD_ENTITY_ID = 'sensor.external_hazard_state';
export const EXTERNAL_PROVIDER_PREFIX = 'sensor.external_provider_';

export interface EntitySnapshot {
  state: string;
  attributes: Record<string, unknown>;
  last_changed?: string;
  last_updated?: string;
}

export type EntityMap = Record<string, EntitySnapshot>;

export type FaultStatus =
  | 'not_evaluated'
  | 'pass'
  | 'pending_failure'
  | 'fail'
  | 'pending_recovery'
  | 'unevaluable'
  | 'inhibited'
  | 'disabled'
  | 'unavailable'
  | 'unknown';
export type RecoveryStatus =
  | 'to_perform'
  | 'awaiting_confirmation'
  | 'executing'
  | 'confirmed'
  | 'failed'
  | 'timed_out'
  | 'do_not_perform'
  | 'unavailable'
  | 'unknown';
export type StatusTone = 'safe' | 'critical' | 'danger' | 'warning' | 'info' | 'muted';
export type FaultCategory = 'H' | 'D' | 'unknown';

export interface FaultDiagnosticData {
  freezeFrame: Record<string, unknown> | null;
}

export interface FaultView {
  entityId: string;
  faultId?: string;
  name: string;
  description: string;
  locations: string[];
  level: number | null;
  state: string;
  status: FaultStatus;
  active: boolean | null;
  category: FaultCategory;
  latched: boolean | null;
  contributors: string[];
  activeContributors: string[];
  shadowedBy: string[];
  notificationTag: string;
  diagnosticData: FaultDiagnosticData;
  retainedHeating?: RetainedHeatingIncident[];
  retainedHeatingUnknown?: boolean;
  lastChanged?: string;
}

export interface RecoveryView {
  entityId: string;
  proposalId: string;
  name: string;
  description: string;
  instruction: string;
  executionPolicy: string;
  confirmationToken: string;
  reason: string;
  source: string;
  expectedResult?: string;
  faultId?: string;
  completionCondition?: string;
  manualReportAllowed?: boolean;
  reportToken?: string;
  proposalInstanceId?: string;
  blockedReason?: string;
  evidenceAt?: string;
  evidenceSource?: string;
  reportStatus?: string;
  reportedAt?: string;
  reportSource?: string;
  latestOutcome?: {
    outcome: 'completed' | 'withdrawn' | 'failed' | 'timed_out';
    recordedAt: string;
    evidenceAt?: string;
    evidenceSource?: string;
    reportedAt?: string;
    reportSource?: string;
  };
  validUntil?: string;
  expiresAt?: number;
  actuatorEntityId: string;
  state: string;
  status: RecoveryStatus;
  lastChanged?: string;
}

export interface TemperatureView {
  entityId: string;
  name: string;
  roomName: string;
  state: number | null;
  unit: string;
  rateEntityId: string;
  rate: number | null;
  accelerationEntityId: string;
  acceleration: number | null;
  lowThreshold: number | null;
  highThreshold: number | null;
  lowForecast: TemperatureForecastView;
  highForecast: TemperatureForecastView;
  lastUpdated?: string;
}

export interface TemperatureForecastView {
  status: 'risk' | 'within_limits' | 'unevaluable' | 'not_evaluated' | 'not_reported' | 'unknown';
  symptomId: string;
  temperature: number | null;
  rate: number | null;
  modeledTemperature: number | null;
  threshold: number | null;
  timespanHours: number | null;
  evaluatedAt?: string;
  activeFault: boolean | null;
}

export type SafetyDoorStatus = 'active' | 'blocked' | 'inactive' | 'unavailable' | 'unknown';

export type SafetyDoorConditionResult = 'pass' | 'blocked' | 'unavailable' | 'not_configured' | 'unknown';

export interface SafetyDoorView {
  entityId: string;
  name: string;
  sourceEntityId: string;
  sourceEntityName: string;
  state: string;
  status: SafetyDoorStatus;
  doorState: 'open' | 'closed' | 'unavailable';
  timeoutSeconds: number | null;
  openDurationSeconds: number;
  remainingSeconds: number;
  conditionEntityId: string;
  conditionEntityName: string;
  conditionState: string;
  conditionResult: SafetyDoorConditionResult;
  openedAt?: string;
  lastUpdated?: string;
}

export interface ActivityItem {
  entityId: string;
  name: string;
  state: string;
  category: 'system' | 'fault' | 'recovery';
  timestamp?: string;
}

export interface SafetySummary {
  label: string;
  detail: string;
  tone: StatusTone;
  effectiveLevel: number | null;
  activeFaultCount: number;
  informationalFaultCount: number;
  shadowedFaultCount: number;
  actionableRecoveryCount: number;
}

export const LEVEL_PRESENTATION: Record<number, { label: string; shortLabel: string; tone: StatusTone }> = {
  1: { label: 'Zagrożenie krytyczne', shortLabel: 'L1', tone: 'critical' },
  2: { label: 'Zagrożenie', shortLabel: 'L2', tone: 'danger' },
  3: { label: 'Usterka', shortLabel: 'L3', tone: 'warning' },
  4: { label: 'Usterka informacyjna', shortLabel: 'L4', tone: 'info' },
};

const SYSTEM_LEVEL_BY_STATE: Record<string, number> = {
  no_faults: 0,
  working: 0,
  emergency: 1,
  hazard: 2,
  warning: 3,
  information: 4,
};

export function systemStatePresentation(state: unknown): { label: string; tone: StatusTone } {
  const normalized = normalizeState(state);
  if (normalized === 'no_faults' || normalized === 'working' || normalized === 'safe' || normalized === '0') {
    return { label: 'Brak aktywnych usterek', tone: 'safe' };
  }
  if (normalized === 'stopped') return { label: 'Zatrzymany', tone: 'critical' };
  const level = parseSystemLevel(normalized);
  const presentation = level === null ? undefined : LEVEL_PRESENTATION[level];
  return presentation ? { label: presentation.label, tone: presentation.tone } : { label: String(state ?? 'Stan nieznany'), tone: 'muted' };
}

export type ExternalHazardStatus = 'clear' | 'watch' | 'warning' | 'severe' | 'unavailable' | 'unknown';
export type ExternalProviderStatus = 'ok' | 'stale' | 'unavailable' | 'schema_error' | 'unknown';

export interface ExternalProviderView {
  entityId: string;
  name: string;
  provider: string;
  capability: string;
  hazards?: string[];
  status: ExternalProviderStatus;
  state: string;
  lastAttemptAt?: string;
  lastSuccessAt?: string;
  consecutiveFailures: number;
  detailCode: string;
  observationCount: number | null;
  runtimeId?: string;
  dataKind?: string;
  staleAfterSeconds?: number;
  observations: ExternalObservationView[];
  warnings: OfficialWarningView[];
  warningsComplete?: boolean;
  lastUpdated?: string;
}

export interface ExternalObservationView {
  id: string;
  hazardType: string;
  providerLevel: string;
  observedAt?: string;
  validTo?: string;
  displayValue: string;
  displayUnit: string;
}

export interface AirQualityPresentation {
  status: 'current' | 'stale' | 'unavailable';
  label: string;
  detail: string;
  tone: StatusTone;
  sourceName: string;
}

export interface OfficialWarningView {
  id: string;
  provider: string;
  sourceName: string;
  eventName: string;
  degree: string;
  probability: string;
  validFrom?: string;
  validTo?: string;
  publishedAt?: string;
  regions: string[];
  content: string;
  comment: string;
  office: string;
  locallyApplicable: boolean;
}

export interface AdviceInhibitionView {
  reason: string;
  source: string;
  validUntil?: string;
}

export interface ExternalHazardView {
  entityId: string;
  status: ExternalHazardStatus;
  state: string;
  activeHazards: string[];
  affectedOpenings: string[];
  adviceInhibition: AdviceInhibitionView[];
  activeSymptomCount: number;
  actuationMode: string;
  lastEvaluatedAt?: string;
  lastUpdated?: string;
  providers: ExternalProviderView[];
  officialWarnings: OfficialWarningView[];
  officialWarningsConfigured: boolean;
  coverageDetails?: ExternalCoverageView[];
  categories: ExternalCategoryView[];
  monitoringActive: boolean;
  monitoringEvaluated: boolean;
  retainedWarnings: OfficialWarningView[];
  retainedDanger: boolean;
  runtimeId?: string;
  testPreview?: ExternalTestPreview;
}

export interface ExternalCategoryView {
  capability: ExternalCapability;
  label: string;
  provider: string | null;
  name: string;
  hazards: string[];
  selectionState: 'enabled' | 'disabled' | 'component_disabled' | 'unknown' | 'test';
  evidenceState:
    | 'unknown'
    | 'unsupported'
    | 'awaiting_evidence'
    | 'unavailable'
    | 'stale'
    | 'healthy_empty'
    | 'active'
    | 'available'
    | 'not_evaluated';
  currentCount: number | null;
  diagnostic?: ExternalProviderView;
}
export interface ExternalTestPreview {
  provider: string;
  name: string;
  scenario: string;
  health: ExternalProviderStatus;
  count: number;
  observations: ExternalObservationView[];
  warnings: OfficialWarningView[];
}
interface AppliedExternalSelection {
  runtimeId: string;
  componentEnabled: boolean;
  selections: Record<ExternalCapability, { provider: string | null; data_kind: 'live' | 'synthetic' | null; hazards: string[] }>;
}

export interface ExternalCoverageView {
  capability: string;
  hazard: string;
  providers: string[];
  status: 'not_configured' | 'unsupported' | 'awaiting_evidence' | 'unavailable' | 'available' | 'no_current_warnings';
}

const UNAVAILABLE_STATES = new Set(['unavailable', 'unknown', 'none', '']);

export function normalizeState(value: unknown): string {
  return String(value ?? '')
    .trim()
    .toLowerCase()
    .replace(/[\s-]+/g, '_');
}

export function isUnavailable(entity: EntitySnapshot | undefined): boolean {
  return !entity || UNAVAILABLE_STATES.has(normalizeState(entity.state));
}

export function getFaultStatus(state: unknown): FaultStatus {
  const normalized = normalizeState(state);
  if (['not_evaluated', 'pass', 'pending_failure', 'fail', 'pending_recovery', 'unevaluable', 'inhibited', 'disabled'].includes(normalized))
    return normalized as FaultStatus;
  if (UNAVAILABLE_STATES.has(normalized)) return 'unavailable';
  return 'unknown';
}

export function getRecoveryStatus(state: unknown): RecoveryStatus {
  const normalized = normalizeState(state);
  if (normalized === 'to_perform') return 'to_perform';
  if (normalized === 'do_not_perform') return 'do_not_perform';
  if (normalized === 'awaiting_confirmation') return 'awaiting_confirmation';
  if (normalized === 'executing') return 'executing';
  if (normalized === 'confirmed') return 'confirmed';
  if (normalized === 'failed') return 'failed';
  if (normalized === 'timed_out') return 'timed_out';
  if (UNAVAILABLE_STATES.has(normalized)) return 'unavailable';
  return 'unknown';
}

export function getFaultLevel(entity: EntitySnapshot): number | null {
  const rawLevel = entity.attributes.level;
  const match = String(rawLevel ?? '').match(/(?:level_)?([1-4])$/i);
  return match ? Number(match[1]) : null;
}

export function friendlyEntityName(entityId: string, entity?: EntitySnapshot): string {
  const rawName = stringAttribute(entity, 'friendly_name').trim();
  const configuredName = rawName
    .replace(/^Safety Component\s*/i, '')
    .replace(/^Fault:\s*/i, '')
    .replace(/^Recovery\s*/i, '')
    .replace(/^Safety Door:\s*/i, '')
    .replace(/^ManipulateWindow\s*/i, '');
  const fallback = entityId.split('.', 2)[1] ?? entityId;
  const unnamed = entityId.startsWith(FAULT_PREFIX)
    ? 'Usterka bez nazwy'
    : entityId.startsWith(RECOVERY_PREFIX)
      ? 'Zalecenie bez nazwy'
      : 'Encja bez nazwy';
  if (configuredName && !/^(?:Fault:|Recovery\s|Safety Door:|ManipulateWindow)/i.test(rawName.replace(/^Safety Component\s*/i, '')))
    return configuredName;
  const generatedFallback = configuredName && /\s|[^\u0020-\u007e]/.test(configuredName) ? configuredName : unnamed;
  return localizedTechnicalName(configuredName || fallback.replace(/^(fault|recovery)_/, ''), generatedFallback);
}

export function getFaults(entities: EntityMap): FaultView[] {
  const statusPriority: Record<FaultStatus, number> = {
    fail: 0,
    pending_recovery: 1,
    unevaluable: 2,
    pending_failure: 3,
    inhibited: 4,
    disabled: 5,
    unavailable: 6,
    unknown: 7,
    not_evaluated: 8,
    pass: 9,
  };

  return Object.entries(entities)
    .filter(([entityId]) => entityId.startsWith(FAULT_PREFIX))
    .map(([entityId, entity]) => ({
      entityId,
      faultId: stringAttribute(entity, 'fault_id') || entityId.slice(FAULT_PREFIX.length),
      name: friendlyEntityName(entityId, entity),
      description: stringAttribute(entity, 'description'),
      locations: entityLocations(entity),
      level: getFaultLevel(entity),
      state: entity.state,
      status: getFaultStatus(entity.state),
      active: typeof entity.attributes.active === 'boolean' ? entity.attributes.active : null,
      category: faultCategoryAttribute(entity),
      latched: typeof entity.attributes.latched === 'boolean' ? entity.attributes.latched : null,
      contributors: stringArrayAttribute(entity, 'contributors'),
      activeContributors: stringArrayAttribute(entity, 'active_contributors'),
      shadowedBy: stringArrayAttribute(entity, 'shadowed_by'),
      notificationTag: stringAttribute(entity, 'notification_tag'),
      diagnosticData: {
        freezeFrame: getFreezeFrame(entity),
      },
      ...(isHeatingFaultId(entity.attributes.fault_id) && entity.attributes.active !== false
        ? {
            retainedHeating: decodeRetainedHeatingRows(entity.attributes.retained_assertions, entity.attributes.fault_id),
            retainedHeatingUnknown: entity.attributes.retained_hazard_unknown === true,
          }
        : {}),
      lastChanged: entity.last_changed,
    }))
    .sort(
      (left, right) =>
        compareFaultPriority(left, right) ||
        statusPriority[left.status] - statusPriority[right.status] ||
        left.name.localeCompare(right.name, 'pl')
    );
}

/** Keep hazard severity ahead of diagnostic category, activity and wording. */
export function compareFaultPriority(left: FaultView, right: FaultView): number {
  return (
    Number(left.category === 'D') - Number(right.category === 'D') ||
    (left.level ?? 99) - (right.level ?? 99) ||
    Number(right.active === true || right.latched === true) - Number(left.active === true || left.latched === true)
  );
}

export function faultNeedsVerification(fault: FaultView): boolean {
  return fault.active === null || ['unavailable', 'unknown', 'not_evaluated', 'unevaluable'].includes(fault.status);
}

export function faultNeedsAttention(fault: FaultView): boolean {
  return fault.active === true || faultNeedsVerification(fault) || fault.status === 'pending_failure';
}

export function getFreezeFrame(entity: EntitySnapshot): Record<string, unknown> | null {
  const frame = recordAttribute(entity, 'freeze_frame');
  if (!frame) return null;
  const legacy = frame.version === 2 ? null : recordAttribute(entity, 'extended_data');
  return { ...legacy, ...frame };
}

export function entityLocations(entity: EntitySnapshot): string[] {
  return stringAttribute(entity, 'area_name') ? [stringAttribute(entity, 'area_name')] : splitLocations(entity.attributes.location);
}

export function getRecoveries(entities: EntityMap): RecoveryView[] {
  const statusPriority: Record<RecoveryStatus, number> = {
    failed: 0,
    timed_out: 1,
    awaiting_confirmation: 2,
    to_perform: 3,
    executing: 4,
    unavailable: 5,
    unknown: 6,
    confirmed: 7,
    do_not_perform: 8,
  };

  return Object.entries(entities)
    .filter(([entityId]) => entityId.startsWith(RECOVERY_PREFIX))
    .flatMap(([entityId, entity]) => {
      const proposals = Array.isArray(entity.attributes.proposals) ? entity.attributes.proposals : [];
      const outcomes = Array.isArray(entity.attributes.recent_outcomes) ? entity.attributes.recent_outcomes : [];
      const latest = outcomes.find(raw => {
        if (!raw || typeof raw !== 'object') return false;
        const record = raw as Record<string, unknown>;
        return (
          ['completed', 'withdrawn', 'failed', 'timed_out'].includes(String(record.outcome)) &&
          typeof record.recorded_at === 'string' &&
          Number.isFinite(Date.parse(record.recorded_at))
        );
      }) as Record<string, unknown> | undefined;
      const latestOutcome = latest
        ? {
            outcome: latest.outcome as 'completed' | 'withdrawn' | 'failed' | 'timed_out',
            recordedAt: latest.recorded_at as string,
            ...(typeof latest.evidence_at === 'string' ? { evidenceAt: latest.evidence_at } : {}),
            ...(typeof latest.evidence_source === 'string' ? { evidenceSource: latest.evidence_source } : {}),
            ...(typeof latest.reported_at === 'string' ? { reportedAt: latest.reported_at } : {}),
            ...(typeof latest.report_source === 'string' ? { reportSource: latest.report_source } : {}),
          }
        : undefined;
      if (proposals.length === 0) {
        return [
          {
            entityId,
            proposalId: entityId,
            name: friendlyEntityName(entityId, entity),
            description: stringAttribute(entity, 'description'),
            instruction: stringAttribute(entity, 'description'),
            executionPolicy: 'manual',
            confirmationToken: '',
            reason: '',
            source: '',
            latestOutcome,
            actuatorEntityId: '',
            state: entity.state,
            status: getRecoveryStatus(entity.state),
            lastChanged: entity.last_changed,
          },
        ];
      }
      return proposals.flatMap(raw => {
        if (!raw || typeof raw !== 'object') return [];
        const proposal = raw as Record<string, unknown>;
        const proposalId = String(proposal.proposal_id ?? '');
        if (!proposalId) return [];
        const status = getRecoveryStatus(proposal.status);
        return [
          {
            entityId,
            proposalId,
            name: friendlyEntityName(entityId, entity),
            description: String(proposal.instruction ?? stringAttribute(entity, 'description')),
            instruction: String(proposal.instruction ?? ''),
            executionPolicy: String(proposal.execution_policy ?? 'manual'),
            confirmationToken: String(proposal.confirmation_token ?? ''),
            reason: String(proposal.reason ?? ''),
            source: String(proposal.source ?? ''),
            expectedResult: typeof proposal.expected_result === 'string' ? proposal.expected_result : undefined,
            faultId: typeof proposal.fault_id === 'string' ? proposal.fault_id : undefined,
            completionCondition: typeof proposal.completion_condition === 'string' ? proposal.completion_condition : undefined,
            manualReportAllowed: proposal.manual_report_allowed === true,
            reportToken: typeof proposal.report_token === 'string' ? proposal.report_token : undefined,
            proposalInstanceId: typeof proposal.proposal_instance_id === 'string' ? proposal.proposal_instance_id : undefined,
            blockedReason: typeof proposal.blocked_reason === 'string' ? proposal.blocked_reason : undefined,
            evidenceAt: typeof proposal.evidence_at === 'string' ? proposal.evidence_at : undefined,
            evidenceSource: typeof proposal.evidence_source === 'string' ? proposal.evidence_source : undefined,
            reportStatus: typeof proposal.report_status === 'string' ? proposal.report_status : undefined,
            reportedAt: typeof proposal.reported_at === 'string' ? proposal.reported_at : undefined,
            reportSource: typeof proposal.report_source === 'string' ? proposal.report_source : undefined,
            latestOutcome,
            validUntil: proposal.valid_until ? String(proposal.valid_until) : undefined,
            expiresAt: typeof proposal.expires_at === 'number' ? proposal.expires_at : undefined,
            actuatorEntityId: String(proposal.actuator_entity_id ?? ''),
            state: String(proposal.status ?? entity.state),
            status,
            lastChanged: entity.last_changed,
          },
        ];
      });
    })
    .sort((left, right) => statusPriority[left.status] - statusPriority[right.status] || left.name.localeCompare(right.name, 'pl'));
}

/** Match only the published stable fault ID; names and locations are not identity. */
export function recoveriesForFault(fault: FaultView, recoveries: RecoveryView[]): RecoveryView[] {
  const faultId = fault.faultId || fault.entityId.slice(FAULT_PREFIX.length);
  return recoveries.filter(recovery => recovery.faultId === faultId);
}

/** Returns true when a recovery sensor needs an action or diagnostic attention. */
export function recoveryNeedsAttention(recovery: RecoveryView): boolean {
  return Boolean(recovery.blockedReason) || !['do_not_perform', 'confirmed'].includes(recovery.status);
}

/** Show current recommendations in their incident's order, with diagnostics last. */
export function currentRecoveries(recoveries: RecoveryView[], faults: FaultView[]): RecoveryView[] {
  const byFault = new Map(faults.map(fault => [fault.faultId || fault.entityId.slice(FAULT_PREFIX.length), fault]));
  const owner = (recovery: RecoveryView): FaultView | undefined => (recovery.faultId ? byFault.get(recovery.faultId) : undefined);
  return recoveries
    .filter(recovery => {
      if (!recoveryNeedsAttention(recovery)) return false;
      if (recovery.status === 'executing') return true;
      const fault = owner(recovery);
      if (fault) return faultNeedsAttention(fault) || fault.latched === true;
      // Missing legacy/catalogue sensors do not establish a current action.
      return !['unknown', 'unavailable'].includes(recovery.status);
    })
    .sort((left, right) => {
      const leftOwner = owner(left),
        rightOwner = owner(right);
      if (leftOwner && rightOwner) return compareFaultPriority(leftOwner, rightOwner);
      return Number(Boolean(rightOwner)) - Number(Boolean(leftOwner));
    });
}

export function getMonitoredTemperatures(entities: EntityMap): TemperatureView[] {
  return Object.entries(entities)
    .filter(([entityId, entity]) => isSafetyRateEntity(entityId, entity))
    .flatMap(([rateEntityId, rateEntity]) => {
      const entityId = rateEntityId.slice(0, -'_rate'.length);
      const accelerationEntityId = `${entityId}_rateofrate`;
      const sourceEntity = entities[entityId];
      if (!sourceEntity) return [];
      const lowThresholdEntity = entities[`${entityId}_low_threshold`];
      const highThresholdEntity = entities[`${entityId}_high_threshold`];

      return [
        {
          entityId,
          name: friendlyEntityName(entityId, sourceEntity),
          roomName: temperatureRoomName(sourceEntity, lowThresholdEntity, highThresholdEntity),
          state: numericState(sourceEntity.state),
          unit: stringAttribute(sourceEntity, 'unit_of_measurement') || '°C',
          rateEntityId,
          rate: numericState(rateEntity.state),
          accelerationEntityId,
          acceleration: numericState(entities[accelerationEntityId]?.state),
          lowThreshold: numericState(lowThresholdEntity?.state) ?? numericAttribute(rateEntity, 'low_temperature_threshold'),
          highThreshold: numericState(highThresholdEntity?.state) ?? numericAttribute(rateEntity, 'high_temperature_threshold'),
          lowForecast: temperatureForecast(lowThresholdEntity, entities['sensor.fault_riskytemperatureforecast']),
          highForecast: temperatureForecast(highThresholdEntity, entities['sensor.fault_riskytemperatureforecast']),
          lastUpdated: latestTimestamp(
            sourceEntity.last_updated,
            rateEntity.last_updated,
            lowThresholdEntity?.last_updated,
            highThresholdEntity?.last_updated
          ),
        },
      ];
    })
    .sort((left, right) => left.name.localeCompare(right.name, 'pl'));
}

/** Keep the backend's last predicate observation separate from qualified fault state. */
function temperatureForecast(entity: EntitySnapshot | undefined, fault: EntitySnapshot | undefined): TemperatureForecastView {
  const raw = entity?.attributes.forecast_evaluation;
  const observation = raw && typeof raw === 'object' && !Array.isArray(raw) ? (raw as Record<string, unknown>) : null;
  const symptomId = typeof observation?.symptom_id === 'string' ? observation.symptom_id : '';
  const contributors = fault?.attributes.active_contributors;
  const validContributors = Array.isArray(contributors) && contributors.every(item => typeof item === 'string');
  const faultAvailable = fault && !UNAVAILABLE_STATES.has(normalizeState(fault.state));
  const activeFault = !faultAvailable
    ? null
    : fault.attributes.active === false
      ? false
      : fault.attributes.active === true && symptomId && validContributors
        ? (contributors as string[]).includes(symptomId)
        : null;
  const finite = (value: unknown): number | null => (typeof value === 'number' && Number.isFinite(value) ? value : null);
  const threshold = finite(observation?.threshold_c);
  const timespanHours = finite(observation?.forecast_timespan_hours);
  const evaluatedAt =
    typeof observation?.evaluated_at === 'string' && Number.isFinite(Date.parse(observation.evaluated_at))
      ? observation.evaluated_at
      : undefined;
  const temperature = finite(observation?.temperature_c);
  const rate = finite(observation?.rate_per_minute);
  const modeledTemperature = finite(observation?.modeled_temperature_c);
  const rawStatus = observation?.status;
  let status: TemperatureForecastView['status'] =
    !observation && raw === undefined
      ? 'not_reported'
      : rawStatus === 'risk' || rawStatus === 'within_limits' || rawStatus === 'unevaluable' || rawStatus === 'not_evaluated'
        ? rawStatus
        : 'unknown';
  if (entity && numericState(entity.state) === null) status = 'unevaluable';
  if (
    (status === 'risk' || status === 'within_limits') &&
    (!symptomId ||
      temperature === null ||
      rate === null ||
      modeledTemperature === null ||
      threshold === null ||
      timespanHours === null ||
      timespanHours <= 0 ||
      !evaluatedAt)
  )
    status = 'unevaluable';
  const evaluable = status === 'risk' || status === 'within_limits';
  return {
    status,
    symptomId,
    temperature: evaluable ? temperature : null,
    rate: evaluable ? rate : null,
    modeledTemperature: evaluable ? modeledTemperature : null,
    threshold,
    timespanHours,
    evaluatedAt,
    activeFault,
  };
}

export function getSafetyDoors(entities: EntityMap): SafetyDoorView[] {
  const statusPriority: Record<SafetyDoorStatus, number> = {
    active: 0,
    blocked: 1,
    unavailable: 2,
    unknown: 3,
    inactive: 4,
  };

  return Object.entries(entities)
    .filter(([entityId]) => entityId.startsWith(SAFETY_DOOR_PREFIX))
    .map(([entityId, entity]) => {
      const normalizedState = normalizeState(entity.state);
      const rawDoorState = normalizeState(entity.attributes.door_state);
      const doorState: SafetyDoorView['doorState'] = rawDoorState === 'open' || rawDoorState === 'closed' ? rawDoorState : 'unavailable';
      const status: SafetyDoorStatus =
        normalizedState === 'active'
          ? 'active'
          : normalizedState === 'blocked'
            ? 'blocked'
            : normalizedState === 'inactive'
              ? 'inactive'
              : UNAVAILABLE_STATES.has(normalizedState)
                ? 'unavailable'
                : 'unknown';
      const openedAt = optionalStringAttribute(entity, 'opened_at');
      const reportedOpenDuration = numericAttribute(entity, 'open_duration_seconds') ?? 0;
      const liveOpenDuration =
        doorState === 'open' && openedAt ? Math.max(reportedOpenDuration, elapsedSeconds(openedAt)) : reportedOpenDuration;
      const timeoutSeconds = numericAttribute(entity, 'timeout_seconds');
      const rawConditionResult = normalizeState(entity.attributes.condition_result);
      const conditionResult: SafetyDoorConditionResult =
        rawConditionResult === 'pass' ||
        rawConditionResult === 'blocked' ||
        rawConditionResult === 'unavailable' ||
        rawConditionResult === 'not_configured'
          ? rawConditionResult
          : 'unknown';
      const reportedRemainingSeconds = numericAttribute(entity, 'remaining_seconds') ?? 0;
      const sourceEntityId = stringAttribute(entity, 'source_entity');
      const conditionEntityId = stringAttribute(entity, 'condition_entity');

      return {
        entityId,
        name:
          sourceEntityId && entities[sourceEntityId]?.attributes.friendly_name
            ? friendlyEntityName(sourceEntityId, entities[sourceEntityId])
            : friendlyEntityName(entityId, entity),
        sourceEntityId,
        sourceEntityName: sourceEntityId
          ? friendlyEntityName(sourceEntityId, entities[sourceEntityId])
          : friendlyEntityName(entityId, entity),
        state: entity.state,
        status,
        doorState,
        timeoutSeconds,
        openDurationSeconds: liveOpenDuration,
        remainingSeconds:
          status === 'blocked' || timeoutSeconds === null ? reportedRemainingSeconds : Math.max(0, timeoutSeconds - liveOpenDuration),
        conditionEntityId,
        conditionEntityName: conditionEntityId ? friendlyEntityName(conditionEntityId, entities[conditionEntityId]) : '',
        conditionState: stringAttribute(entity, 'condition_state'),
        conditionResult,
        openedAt,
        lastUpdated: entity.last_updated ?? entity.last_changed,
      };
    })
    .sort(
      (left, right) =>
        statusPriority[left.status] - statusPriority[right.status] ||
        Number(right.doorState === 'open') - Number(left.doorState === 'open') ||
        left.name.localeCompare(right.name, 'pl')
    );
}

const externalHazards = new Set(['frost', 'wind', 'rain', 'storm', 'outdoor_air_pollution']);
function objectAttribute(value: unknown): Record<string, unknown> {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : {};
}
function boundedIdentity(value: unknown): value is string {
  return typeof value === 'string' && /^[A-Za-z0-9_-]{1,128}$/.test(value) && !['__proto__', 'constructor', 'prototype'].includes(value);
}
function appliedExternalSelection(entity: EntitySnapshot | undefined): AppliedExternalSelection | undefined {
  if (!entity || entity.state !== 'ready') return undefined;
  const attributes = entity.attributes;
  if (attributes.schema_version !== 1 || !boundedIdentity(attributes.runtime_id) || typeof attributes.component_enabled !== 'boolean')
    return undefined;
  const selections = objectAttribute(attributes.selections);
  if (Object.keys(selections).length !== 3 || !EXTERNAL_CAPABILITIES.every(key => Object.prototype.hasOwnProperty.call(selections, key)))
    return undefined;
  for (const capability of EXTERNAL_CAPABILITIES) {
    const choice = objectAttribute(selections[capability]);
    if (
      Object.keys(choice).some(key => !['provider', 'data_kind', 'hazards'].includes(key)) ||
      !Array.isArray(choice.hazards) ||
      choice.hazards.length > 5 ||
      new Set(choice.hazards).size !== choice.hazards.length ||
      choice.hazards.some(hazard => typeof hazard !== 'string' || !externalHazards.has(hazard))
    )
      return undefined;
    if (choice.provider === null) {
      if (choice.data_kind !== null || choice.hazards.length) return undefined;
    } else if (!boundedIdentity(choice.provider) || !['live', 'synthetic'].includes(String(choice.data_kind)) || !choice.hazards.length)
      return undefined;
    if (
      choice.hazards.some(hazard =>
        capability === 'OutdoorAirQuality' ? hazard !== 'outdoor_air_pollution' : hazard === 'outdoor_air_pollution'
      )
    )
      return undefined;
  }
  return {
    runtimeId: attributes.runtime_id,
    componentEnabled: attributes.component_enabled,
    selections: selections as AppliedExternalSelection['selections'],
  };
}

/** Project applied category selections; retained diagnostics never prove current monitoring. */
export function getExternalHazardMonitoring(entities: EntityMap, now = Date.now()): ExternalHazardView {
  const aggregate = entities[EXTERNAL_HAZARD_ENTITY_ID];
  const normalizedState = normalizeState(aggregate?.state);
  const status: ExternalHazardStatus = ['clear', 'watch', 'warning', 'severe', 'unavailable'].includes(normalizedState)
    ? (normalizedState as ExternalHazardStatus)
    : normalizedState
      ? 'unknown'
      : 'unavailable';
  const applied = appliedExternalSelection(entities['sensor.external_source_selection']);
  const providers: ExternalProviderView[] = Object.entries(entities)
    .filter(([id, entity]) => id.startsWith(EXTERNAL_PROVIDER_PREFIX) && entity.attributes.data_kind !== 'synthetic')
    .map(([entityId, entity]) => {
      const state = normalizeState(entity.state);
      const provider = stringAttribute(entity, 'provider');
      const name = stringAttribute(entity, 'provider_name') || friendlyEntityName(entityId, entity);
      const count = numericAttribute(entity, 'observation_count');
      const warnings = officialWarningsAttribute(entity, provider, name);
      const rawWarnings = entity.attributes.warnings;
      return {
        entityId,
        name,
        provider,
        capability: stringAttribute(entity, 'capability'),
        hazards: stringArrayAttribute(entity, 'hazards'),
        status: (['ok', 'stale', 'unavailable', 'schema_error'].includes(state) ? state : 'unknown') as ExternalProviderStatus,
        state: entity.state,
        lastAttemptAt: optionalStringAttribute(entity, 'last_attempt_at'),
        lastSuccessAt: optionalStringAttribute(entity, 'last_success_at'),
        consecutiveFailures: numericAttribute(entity, 'consecutive_failures') ?? 0,
        detailCode: stringAttribute(entity, 'detail_code'),
        observationCount: count !== null && Number.isInteger(count) && count >= 0 ? count : null,
        runtimeId: optionalStringAttribute(entity, 'runtime_id'),
        dataKind: optionalStringAttribute(entity, 'data_kind'),
        staleAfterSeconds: numericAttribute(entity, 'stale_after_seconds') ?? undefined,
        observations: externalObservationsAttribute(entity),
        warnings,
        warningsComplete: Array.isArray(rawWarnings) && rawWarnings.length <= 64 && warnings.length === rawWarnings.length,
        lastUpdated: entity.last_updated ?? entity.last_changed,
      };
    });
  const categories: ExternalCategoryView[] = EXTERNAL_CAPABILITIES.map(capability => {
    const choice = applied?.selections[capability];
    const base: ExternalCategoryView = {
      capability,
      label: CATEGORY_LABELS[capability],
      provider: choice?.provider ?? null,
      name: '',
      hazards: choice?.hazards ?? [],
      selectionState: 'unknown',
      evidenceState: 'unknown',
      currentCount: null,
    };
    if (!applied || !choice) return base;
    if (!applied.componentEnabled) return { ...base, selectionState: 'component_disabled', evidenceState: 'not_evaluated' };
    if (choice.provider === null) return { ...base, selectionState: 'disabled', evidenceState: 'not_evaluated' };
    if (choice.data_kind === 'synthetic')
      return { ...base, name: 'Źródło testowe', selectionState: 'test', evidenceState: 'not_evaluated' };
    const diagnostic = providers.find(
      provider =>
        provider.provider === choice.provider &&
        provider.capability === capability &&
        provider.dataKind === 'live' &&
        provider.runtimeId === applied.runtimeId
    );
    const active = { ...base, selectionState: 'enabled' as const, name: diagnostic?.name ?? choice.provider, diagnostic };
    if (!diagnostic || diagnostic.status === 'unknown') return { ...active, evidenceState: 'awaiting_evidence' };
    if (diagnostic.status === 'unavailable' || diagnostic.status === 'schema_error') return { ...active, evidenceState: 'unavailable' };
    const success = diagnostic.lastSuccessAt ? Date.parse(diagnostic.lastSuccessAt) : Number.NaN;
    const staleBudget = diagnostic.staleAfterSeconds;
    const fresh =
      Number.isFinite(success) &&
      success <= now &&
      typeof staleBudget === 'number' &&
      staleBudget > 0 &&
      now - success <= staleBudget * 1000;
    if (diagnostic.status === 'stale' || !fresh)
      return { ...active, diagnostic: { ...diagnostic, status: 'stale' }, evidenceState: 'stale' };
    if (capability === 'OfficialWeatherWarnings') {
      if (diagnostic.observationCount === null || !diagnostic.warningsComplete) return { ...active, evidenceState: 'awaiting_evidence' };
      const count = diagnostic.warnings.filter(warning => warning.locallyApplicable).length || diagnostic.observationCount;
      return { ...active, evidenceState: count === 0 ? 'healthy_empty' : 'active', currentCount: count };
    }
    return { ...active, evidenceState: 'available', currentCount: diagnostic.observationCount };
  });
  const official = categories.find(category => category.capability === 'OfficialWeatherWarnings')!;
  const currentProvider =
    official.selectionState === 'enabled' && ['healthy_empty', 'active'].includes(official.evidenceState) ? official.diagnostic : undefined;
  const officialWarnings = (currentProvider?.warnings ?? []).filter(warning => warning.locallyApplicable);
  const retainedWarnings = providers
    .filter(provider => provider !== currentProvider)
    .flatMap(provider => provider.warnings)
    .filter(warning => warning.locallyApplicable);
  const rawPreview = entities['sensor.external_hazard_test_state'];
  const previewAttributes = rawPreview?.attributes;
  const testChoice = categories.find(category => category.selectionState === 'test');
  const previewHealth = previewAttributes?.health;
  let testPreview: ExternalTestPreview | undefined;
  if (
    applied &&
    testChoice &&
    rawPreview &&
    previewAttributes?.schema_version === 1 &&
    previewAttributes.runtime_id === applied.runtimeId &&
    previewAttributes.provider === testChoice.provider &&
    previewAttributes.data_kind === 'synthetic' &&
    ['empty', 'warning', 'unavailable', 'stale'].includes(String(previewAttributes.scenario)) &&
    ['ok', 'stale', 'unavailable', 'schema_error'].includes(String(previewHealth)) &&
    typeof previewAttributes.count === 'number' &&
    Number.isInteger(previewAttributes.count) &&
    previewAttributes.count >= 0 &&
    previewAttributes.count <= 64 &&
    Array.isArray(previewAttributes.observations) &&
    previewAttributes.observations.length <= 64
  ) {
    const name = stringAttribute(rawPreview, 'provider_name') || 'Niemcy — źródło testowe';
    testPreview = {
      provider: testChoice.provider!,
      name,
      scenario: String(previewAttributes.scenario),
      health: previewHealth as ExternalProviderStatus,
      count: previewAttributes.count,
      observations: externalObservationsAttribute(rawPreview),
      warnings: officialWarningsAttribute(rawPreview, testChoice.provider!, name),
    };
    testChoice.name = name;
  }
  const activeHazards = stringArrayAttribute(aggregate, 'active_hazards');
  const affectedOpenings = stringArrayAttribute(aggregate, 'affected_openings');
  let retainedAssertionCount = 0;
  for (const [id, entity] of Object.entries(entities)) {
    if (
      !id.startsWith(FAULT_PREFIX) ||
      entity.attributes.active !== true ||
      !['ExternalWeatherExposure', 'OutdoorAirQualityExposure'].includes(String(entity.attributes.fault_id))
    )
      continue;
    const records = entity.attributes.retained_assertions;
    const bounded = Array.isArray(records) && records.length <= 4096 ? records : [];
    let accepted = 0;
    for (const value of bounded) {
      const record = objectAttribute(value);
      if (
        record.fault_id !== entity.attributes.fault_id ||
        !boundedIdentity(record.symptom_id) ||
        typeof record.hazard !== 'string' ||
        !externalHazards.has(record.hazard)
      )
        continue;
      accepted++;
      if (!activeHazards.includes(record.hazard)) activeHazards.push(record.hazard);
      const context = objectAttribute(record.context);
      const opening =
        typeof context.opening_name === 'string' ? context.opening_name : typeof record.opening === 'string' ? record.opening : '';
      if (opening && opening.length <= 256 && !affectedOpenings.includes(opening)) affectedOpenings.push(opening);
    }
    if (accepted) retainedAssertionCount += accepted;
    else if (entity.attributes.retained_hazard_unknown === true || (Array.isArray(records) && records.length > 0)) {
      retainedAssertionCount++;
      const label =
        entity.attributes.fault_id === 'OutdoorAirQualityExposure'
          ? 'Zachowane zagrożenie jakości powietrza'
          : 'Zachowane zagrożenie pogodowe';
      if (!activeHazards.includes(label)) activeHazards.push(label);
    }
  }
  const monitoringActive = categories.some(category => category.selectionState === 'enabled');
  const monitoringEvaluated =
    aggregate?.attributes.runtime_id === applied?.runtimeId &&
    categories.some(category => ['healthy_empty', 'active', 'available'].includes(category.evidenceState));
  return {
    entityId: EXTERNAL_HAZARD_ENTITY_ID,
    status: retainedAssertionCount && ['clear', 'unknown', 'unavailable'].includes(status) ? 'warning' : status,
    state: aggregate?.state ?? 'unavailable',
    activeHazards,
    affectedOpenings,
    adviceInhibition: adviceInhibitionAttribute(aggregate),
    activeSymptomCount: Math.max(numericAttribute(aggregate, 'active_symptom_count') ?? 0, retainedAssertionCount),
    actuationMode: stringAttribute(aggregate, 'actuation_mode'),
    lastEvaluatedAt: optionalStringAttribute(aggregate, 'last_evaluated_at'),
    lastUpdated: aggregate?.last_updated ?? aggregate?.last_changed,
    providers,
    officialWarnings,
    officialWarningsConfigured: official.selectionState === 'enabled',
    categories,
    monitoringActive,
    monitoringEvaluated,
    retainedWarnings,
    retainedDanger: retainedAssertionCount > 0 || (activeHazards.length > 0 && (!monitoringActive || !monitoringEvaluated)),
    runtimeId: applied?.runtimeId,
    testPreview,
    coverageDetails:
      applied && aggregate?.attributes.runtime_id === applied.runtimeId
        ? externalCoverageAttribute(aggregate).map(item => {
            const choice = applied.selections[item.capability as ExternalCapability];
            return applied.componentEnabled &&
              choice.provider &&
              choice.data_kind === 'live' &&
              item.providers.every(id => id === choice.provider)
              ? item
              : { ...item, providers: [], status: 'not_configured' as const };
          })
        : [],
  };
}

/** Invalidate current monitoring without discarding retained real hazard evidence. */
export function invalidateExternalMonitoring(view: ExternalHazardView): ExternalHazardView {
  return {
    ...view,
    monitoringActive: false,
    monitoringEvaluated: false,
    testPreview: undefined,
    officialWarnings: [],
    officialWarningsConfigured: false,
    retainedWarnings: [...view.retainedWarnings, ...view.officialWarnings],
    categories: view.categories.map(category => ({
      ...category,
      selectionState: 'unknown',
      evidenceState: 'unknown',
      currentCount: null,
      diagnostic: undefined,
    })),
    providers: view.providers.map(provider => ({ ...provider, status: provider.status === 'ok' ? 'stale' : provider.status })),
    status: view.status === 'clear' ? 'unavailable' : view.status,
    coverageDetails: [],
    retainedDanger: view.activeHazards.length > 0,
  };
}

function externalCoverageAttribute(entity: EntitySnapshot | undefined): ExternalCoverageView[] {
  const raw = entity?.attributes.coverage_details;
  if (!Array.isArray(raw)) return [];
  const capabilities = ['WeatherPointModel', 'OfficialWeatherWarnings', 'OutdoorAirQuality'];
  const hazards = ['frost', 'wind', 'rain', 'storm', 'outdoor_air_pollution'];
  const statuses = ['not_configured', 'unsupported', 'awaiting_evidence', 'unavailable', 'available', 'no_current_warnings'];
  return raw.slice(0, 64).flatMap(value => {
    if (!value || typeof value !== 'object') return [];
    const item = value as Record<string, unknown>;
    if (
      typeof item.capability !== 'string' ||
      !capabilities.includes(item.capability) ||
      typeof item.hazard !== 'string' ||
      !hazards.includes(item.hazard) ||
      typeof item.status !== 'string' ||
      !statuses.includes(item.status) ||
      !Array.isArray(item.providers) ||
      item.providers.length > 64 ||
      item.providers.some(provider => typeof provider !== 'string')
    )
      return [];
    const status = (
      item.providers.length === 0 && ['available', 'no_current_warnings'].includes(item.status) ? 'unavailable' : item.status
    ) as ExternalCoverageView['status'];
    return [{ capability: item.capability, hazard: item.hazard, providers: item.providers as string[], status }];
  });
}

export function getAirQualityPresentation(external: ExternalHazardView, now = Date.now()): AirQualityPresentation {
  const category = external.categories.find(item => item.capability === 'OutdoorAirQuality');
  const selected = category?.selectionState === 'enabled' ? category.diagnostic : undefined;
  const openMeteo = selected && category?.evidenceState === 'stale' ? { ...selected, status: 'stale' as const } : selected;
  const openMeteoObservation = openMeteo?.observations.find(observation => observation.hazardType === 'outdoor_air_pollution');

  const value = numericState(openMeteoObservation?.displayValue);
  const expiresAt = openMeteoObservation?.validTo ? Date.parse(openMeteoObservation.validTo) : undefined;
  const invalidExpiry = expiresAt !== undefined && !Number.isFinite(expiresAt);
  if (openMeteo && ['ok', 'stale'].includes(openMeteo.status) && openMeteoObservation && value !== null && value >= 0 && !invalidExpiry) {
    const stale = openMeteo.status === 'stale' || (expiresAt !== undefined && expiresAt <= now);
    const tone: StatusTone = value <= 40 ? 'safe' : value <= 60 ? 'warning' : 'danger';
    return {
      status: stale ? 'stale' : 'current',
      label: europeanAqiLabel(openMeteoObservation),
      detail: stale
        ? 'Ostatni znany model jakości powietrza. Dane nie są aktualne.'
        : 'Bieżący model jakości powietrza dla współrzędnych domu.',
      tone: stale && tone === 'safe' ? 'warning' : tone,
      sourceName: 'Open-Meteo',
    };
  }

  return {
    status: 'unavailable',
    label: 'Brak aktualnych danych',
    detail: 'Żadne źródło jakości powietrza nie przekazało bieżącego indeksu.',
    tone: 'muted',
    sourceName: '',
  };
}

function europeanAqiLabel(observation: ExternalObservationView): string {
  const unit = observation.displayUnit.trim();
  return unit.toUpperCase() === 'EAQI' ? `EAQI ${observation.displayValue}` : `EAQI ${observation.displayValue}${unit ? ` ${unit}` : ''}`;
}

export function observationDisplayName(observation: ExternalObservationView): string {
  const labels: Record<string, string> = {
    frost: 'Mróz i temperatura zewnętrzna',
    wind: 'Wiatr i porywy',
    rain: 'Opady',
    storm: 'Burze',
    official_warning: 'Oficjalne ostrzeżenia dla domu',
  };
  if (observation.hazardType === 'outdoor_air_pollution') {
    return 'Jakość powietrza dla współrzędnych domu';
  }
  return labels[observation.hazardType] ?? 'Inne zagrożenie zewnętrzne';
}

export function localizedEntityState(entityId: string, state: unknown): string {
  const normalized = normalizeState(state);
  if (entityId.startsWith(FAULT_PREFIX)) {
    const labels: Record<FaultStatus, string> = {
      not_evaluated: 'Nieoceniona',
      pass: 'Warunek ustąpił',
      pending_failure: 'Potwierdzanie zagrożenia',
      fail: 'Zagrożenie potwierdzone',
      pending_recovery: 'Potwierdzanie ustąpienia',
      unevaluable: 'Brak wiarygodnej oceny',
      inhibited: 'Czasowo wyłączona',
      disabled: 'Wyłączona',
      unavailable: 'Niedostępna',
      unknown: 'Stan nieznany',
    };
    return labels[getFaultStatus(state)];
  }
  if (entityId.startsWith(RECOVERY_PREFIX)) {
    const labels: Record<RecoveryStatus, string> = {
      to_perform: 'Do wykonania',
      awaiting_confirmation: 'Wymaga potwierdzenia',
      executing: 'W trakcie',
      confirmed: 'Potwierdzone',
      failed: 'Niepowodzenie',
      timed_out: 'Przekroczono czas',
      do_not_perform: 'Brak potrzeby działania',
      unavailable: 'Niedostępne',
      unknown: 'Stan nieznany',
    };
    return labels[getRecoveryStatus(state)];
  }
  if (entityId === SYSTEM_STATE_ENTITY_ID) return systemStatePresentation(state).label;
  if (entityId === HEALTH_ENTITY_ID) {
    const labels: Record<string, string> = {
      running: 'Działa',
      init: 'Uruchamianie',
      invalid_cfg: 'Błędna konfiguracja',
      stopped: 'Zatrzymany',
      unavailable: 'Niedostępny',
      unknown: 'Stan nieznany',
    };
    return labels[normalized] ?? 'Stan nieznany';
  }
  const commonLabels: Record<string, string> = {
    on: entityId.startsWith('binary_sensor.') ? 'Aktywna' : 'Włączona',
    off: entityId.startsWith('binary_sensor.') ? 'Nieaktywna' : 'Wyłączona',
    open: 'Otwarte',
    opened: 'Otwarte',
    closed: 'Zamknięte',
    locked: 'Zablokowane',
    unlocked: 'Odblokowane',
    occupied: 'Obecność wykryta',
    not_occupied: 'Brak obecności',
    unknown: 'Stan nieznany',
    unavailable: 'Niedostępna',
    none: 'Brak danych',
    healthy: 'Sprawna',
    degraded: 'Wymaga uwagi',
    stale: 'Dane nieaktualne',
    current: 'Aktualne',
    attention: 'Wymaga uwagi',
    observed: 'Ocena wykonana',
    active: 'Aktywne',
    inactive: 'Nieaktywne',
    disabled: 'Wyłączone',
    online: 'Połączenie działa',
    offline: 'Brak połączenia',
    full: 'Pełne pokrycie',
    partial: 'Częściowe pokrycie',
    queued: 'Oczekuje w kolejce',
    failed: 'Niepowodzenie',
  };
  if (normalized in commonLabels) return commonLabels[normalized];
  if (typeof state === 'number' && Number.isFinite(state)) return String(state);
  if (typeof state === 'string' && state.trim() !== '' && Number.isFinite(Number(state))) return state;
  return 'Nieznany stan — sprawdź diagnostykę';
}

export function getRecentActivity(entities: EntityMap, limit = 8): ActivityItem[] {
  return Object.entries(entities)
    .filter(
      ([entityId]) =>
        [HEALTH_ENTITY_ID, SYSTEM_STATE_ENTITY_ID].includes(entityId) ||
        entityId.startsWith(FAULT_PREFIX) ||
        entityId.startsWith(RECOVERY_PREFIX)
    )
    .map(([entityId, entity]) => ({
      entityId,
      name: friendlyEntityName(entityId, entity),
      state: entity.state,
      category: activityCategory(entityId),
      timestamp: entity.last_changed ?? entity.last_updated,
    }))
    .sort((left, right) => timestampValue(right.timestamp) - timestampValue(left.timestamp))
    .slice(0, limit);
}

export type SafetyDataAvailability = 'connected' | 'disconnected' | 'stale';

export function getSafetySummary(
  healthEntity: EntitySnapshot | undefined,
  systemEntity: EntitySnapshot | undefined,
  faults: FaultView[],
  recoveries: RecoveryView[],
  availability: SafetyDataAvailability = 'connected',
  historyUnknown = false
): SafetySummary {
  const activeFaults = faults.filter(fault => fault.active === true && fault.level !== 4);
  const informationalFaults = faults.filter(fault => fault.active === true && fault.level === 4);
  const shadowedFaults = activeFaults.filter(fault => fault.shadowedBy.length > 0);
  const uncertainFaults = faults.filter(fault => fault.level !== 4 && faultNeedsVerification(fault));
  const actionableRecoveries = recoveries.filter(recovery => recovery.status === 'to_perform');
  const uncertainRecoveries = recoveries.filter(recovery => {
    if (!['unavailable', 'unknown'].includes(recovery.status)) return false;
    const owners = faults.filter(fault => recoveriesForFault(fault, [recovery]).length > 0);
    return owners.length === 0 || owners.some(fault => fault.level !== 4);
  });
  const base = {
    activeFaultCount: activeFaults.length,
    informationalFaultCount: informationalFaults.length,
    shadowedFaultCount: shadowedFaults.length,
    actionableRecoveryCount: actionableRecoveries.length,
  };

  const reportedHazardLevel = parseSystemLevel(systemEntity?.state);
  const hazards = faults.filter(
    fault => (fault.active === true || fault.latched === true) && fault.category !== 'D' && fault.level !== null && fault.level <= 2
  );
  const hazardLevels = hazards.map(fault => fault.level as number);
  const diagnosticExplainsAggregate = activeFaults.some(fault => fault.category === 'D' && fault.level === reportedHazardLevel);
  if (reportedHazardLevel !== null && reportedHazardLevel > 0 && reportedHazardLevel <= 2 && !diagnosticExplainsAggregate) {
    hazardLevels.push(reportedHazardLevel);
  }
  if (hazardLevels.length > 0) {
    const level = Math.min(...hazardLevels);
    const presentation = LEVEL_PRESENTATION[level];
    const limited =
      availability !== 'connected' || isUnavailable(healthEntity) || isUnavailable(systemEntity) || hazards.some(faultNeedsVerification);
    const detail =
      hazards.length > 0
        ? `${hazards.length} ${polishCount(hazards.length, 'aktywne zagrożenie', 'aktywne zagrożenia', 'aktywnych zagrożeń')}`
        : `Raportowane zagrożenie L${level}`;
    return {
      ...base,
      label: `${presentation.label}${availability === 'disconnected' ? ' · brak połączenia' : availability === 'stale' ? ' · dane nieaktualne' : limited ? ' · dane niepełne' : ''}`,
      detail: `${availability !== 'connected' ? 'Ostatni znany stan: ' : ''}${detail}${limited ? ' · bieżąca ocena zagrożenia wymaga weryfikacji' : ''}`,
      tone: presentation.tone,
      effectiveLevel: level,
    };
  }

  if (diagnosticExplainsAggregate && reportedHazardLevel !== null && reportedHazardLevel <= 2) {
    return {
      ...base,
      label: 'Diagnostyka wymaga uwagi',
      detail:
        availability === 'connected'
          ? 'System zgłasza ograniczenie monitorowania. Sprawdź diagnostykę i bieżące zalecenia.'
          : 'Ostatni znany stan wskazywał ograniczenie monitorowania. Bieżąca ocena jest niedostępna.',
      tone: LEVEL_PRESENTATION[reportedHazardLevel].tone,
      effectiveLevel: reportedHazardLevel,
    };
  }

  if (availability !== 'connected') {
    const reportedLevel = parseSystemLevel(systemEntity?.state);
    const knownLevels = activeFaults.map(fault => fault.level).filter((level): level is number => level !== null);
    if (reportedLevel !== null && reportedLevel > 0 && reportedLevel < 4) knownLevels.push(reportedLevel);
    const hasActiveAlarm = activeFaults.length > 0 || (reportedLevel !== null && reportedLevel > 0 && reportedLevel < 4);
    const effectiveLevel =
      hasActiveAlarm && !activeFaults.some(fault => fault.level === null) && knownLevels.length > 0 ? Math.min(...knownLevels) : null;
    const reason = availability === 'disconnected' ? 'Brak połączenia' : 'Dane nieaktualne';
    return {
      ...base,
      label: hasActiveAlarm ? `${LEVEL_PRESENTATION[effectiveLevel ?? 1].label} · ${reason.toLocaleLowerCase('pl')}` : reason,
      detail: hasActiveAlarm
        ? 'Ostatni znany stan wskazywał aktywną usterkę. Bieżąca ocena jest niedostępna.'
        : 'Bieżąca ocena bezpieczeństwa jest niedostępna. Wyświetlane wartości są ostatnimi znanymi danymi.',
      tone: hasActiveAlarm ? LEVEL_PRESENTATION[effectiveLevel ?? 1].tone : 'muted',
      effectiveLevel,
    };
  }

  if (isUnavailable(healthEntity) || isUnavailable(systemEntity)) {
    return {
      ...base,
      label: 'Dane niedostępne',
      detail: 'Brak aktualnego połączenia z encjami SafetyComponent',
      tone: 'muted',
      effectiveLevel: null,
    };
  }

  const healthState = normalizeState(healthEntity?.state);
  if (healthState !== 'running') {
    const healthLabels: Record<string, string> = {
      init: 'System uruchamia się',
      invalid_cfg: 'Błędna konfiguracja',
      stopped: 'System zatrzymany',
    };
    return {
      ...base,
      label: healthLabels[healthState] ?? 'Stan systemu nieznany',
      detail: stringAttribute(healthEntity, 'configuration_error') || `Stan usługi: ${healthEntity?.state}`,
      tone: healthState === 'init' ? 'warning' : 'critical',
      effectiveLevel: null,
    };
  }

  const knownActiveLevels = activeFaults.map(fault => fault.level).filter((level): level is number => level !== null);
  const hasUnknownActiveLevel = activeFaults.some(fault => fault.level === null);
  const reportedLevel = parseSystemLevel(systemEntity?.state);
  const uncertainEntityCount = uncertainFaults.length + uncertainRecoveries.length + (reportedLevel === null ? 1 : 0);
  const verificationDetail = [
    uncertainFaults.length ? `usterki bez wiarygodnej oceny: ${uncertainFaults.length}` : '',
    uncertainRecoveries.length ? `nieznany stan działań: ${uncertainRecoveries.length}` : '',
    reportedLevel === null ? 'nieznany poziom systemu' : '',
  ]
    .filter(Boolean)
    .join(' · ');
  const hasReportedFault = reportedLevel !== null && reportedLevel > 0 && reportedLevel < 4;

  if (uncertainEntityCount > 0) {
    if (activeFaults.length > 0 || hasReportedFault) {
      const activeDetail =
        activeFaults.length > 0
          ? `${activeFaults.length} ${polishCount(activeFaults.length, 'aktywna usterka', 'aktywne usterki', 'aktywnych usterek')}`
          : `Raportowany poziom systemu: ${reportedLevel}`;

      return {
        ...base,
        label: 'Aktywna usterka · dane niepełne',
        detail: `${activeDetail} · ${uncertainEntityCount} ${polishCount(
          uncertainEntityCount,
          'ocena wymaga weryfikacji',
          'oceny wymagają weryfikacji',
          'ocen wymaga weryfikacji'
        )} (${verificationDetail})`,
        tone: 'critical',
        effectiveLevel: null,
      };
    }

    return {
      ...base,
      label: 'Dane niepełne',
      detail: `${uncertainEntityCount} ${polishCount(
        uncertainEntityCount,
        'ocena wymaga weryfikacji',
        'oceny wymagają weryfikacji',
        'ocen wymaga weryfikacji'
      )} (${verificationDetail})`,
      tone: 'muted',
      effectiveLevel: null,
    };
  }

  const effectiveLevel =
    activeFaults.length > 0
      ? hasUnknownActiveLevel
        ? null
        : Math.min(...knownActiveLevels, ...(hasReportedFault ? [reportedLevel] : []))
      : hasReportedFault
        ? reportedLevel
        : null;

  if (activeFaults.length > 0 || hasReportedFault) {
    const presentation = effectiveLevel ? LEVEL_PRESENTATION[effectiveLevel] : undefined;
    return {
      ...base,
      label: presentation?.label ?? 'Aktywna usterka',
      detail:
        activeFaults.length > 0
          ? `${activeFaults.length} ${polishCount(activeFaults.length, 'aktywna usterka', 'aktywne usterki', 'aktywnych usterek')}${
              hasUnknownActiveLevel ? ' · poziom wymaga weryfikacji' : ''
            }`
          : `Raportowany poziom systemu: ${reportedLevel}`,
      tone: presentation?.tone ?? 'danger',
      effectiveLevel,
    };
  }

  if (historyUnknown) {
    return {
      ...base,
      label: 'Historia bezpieczeństwa wymaga weryfikacji',
      detail: 'Historia sprzed restartu jest niepotwierdzona. Bieżące odczyty i zachowane blokady są pokazywane osobno.',
      tone: 'warning',
      effectiveLevel: null,
    };
  }

  return {
    ...base,
    label: 'System bezpieczny',
    detail:
      informationalFaults.length > 0
        ? `Brak aktywnych usterek · ${informationalFaults.length} ${polishCount(informationalFaults.length, 'informacja do sprawdzenia', 'informacje do sprawdzenia', 'informacji do sprawdzenia')}`
        : 'Brak aktywnych usterek',
    tone: 'safe',
    effectiveLevel: 0,
  };
}

export function formatRelativeTime(timestamp?: string, now = Date.now()): string {
  if (!timestamp) return 'brak danych';
  const value = Date.parse(timestamp);
  if (Number.isNaN(value)) return 'brak danych';

  const seconds = Math.max(0, Math.round((now - value) / 1000));
  if (seconds < 10) return 'przed chwilą';
  if (seconds < 60) return `${seconds} s temu`;
  const minutes = Math.floor(seconds / 60);
  if (minutes < 60) return `${minutes} min temu`;
  const hours = Math.floor(minutes / 60);
  if (hours < 24) return `${hours} godz. temu`;
  const days = Math.floor(hours / 24);
  return `${days} ${polishCount(days, 'dzień', 'dni', 'dni')} temu`;
}

export function formatNumeric(value: number | null, digits = 2): string {
  if (value === null || !Number.isFinite(value)) return '—';
  return new Intl.NumberFormat('pl-PL', {
    minimumFractionDigits: 0,
    maximumFractionDigits: digits,
  }).format(value);
}

export function trendPresentation(rate: number | null): { label: string; className: string; symbol: string } {
  if (rate === null) return { label: 'Brak trendu', className: 'trend-unknown', symbol: '–' };
  if (Math.abs(rate) < 0.005) return { label: 'Stabilna', className: 'trend-stable', symbol: '→' };
  if (rate > 0) return { label: 'Rośnie', className: 'trend-rising', symbol: '↗' };
  return { label: 'Spada', className: 'trend-falling', symbol: '↘' };
}

function stringAttribute(entity: EntitySnapshot | undefined, key: string): string {
  const value = entity?.attributes[key];
  return typeof value === 'string' || typeof value === 'number' ? String(value).trim() : '';
}

function optionalStringAttribute(entity: EntitySnapshot | undefined, key: string): string | undefined {
  const value = stringAttribute(entity, key);
  return value || undefined;
}

function numericAttribute(entity: EntitySnapshot | undefined, key: string): number | null {
  return numericState(entity?.attributes[key]);
}

function stringArrayAttribute(entity: EntitySnapshot | undefined, key: string): string[] {
  const value = entity?.attributes[key];
  if (!Array.isArray(value)) return [];
  return value
    .map(String)
    .map(item => item.trim())
    .filter(Boolean);
}

function recordAttribute(entity: EntitySnapshot | undefined, key: string): Record<string, unknown> | null {
  const value = entity?.attributes[key];
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as Record<string, unknown>) : null;
}

function faultCategoryAttribute(entity: EntitySnapshot): FaultCategory {
  const category = stringAttribute(entity, 'category').toUpperCase();
  return category === 'H' || category === 'D' ? category : 'unknown';
}

function adviceInhibitionAttribute(entity: EntitySnapshot | undefined): AdviceInhibitionView[] {
  const value = entity?.attributes.advice_inhibition;
  if (!Array.isArray(value)) return [];
  return value.flatMap(item => {
    if (!item || typeof item !== 'object') return [];
    const record = item as Record<string, unknown>;
    const reason = typeof record.reason === 'string' ? record.reason : '';
    const source = typeof record.source === 'string' ? record.source : '';
    const validUntil = typeof record.valid_until === 'string' ? record.valid_until : undefined;
    return reason && source ? [{ reason, source, validUntil }] : [];
  });
}

function officialWarningsAttribute(entity: EntitySnapshot, provider: string, sourceName: string): OfficialWarningView[] {
  const value = entity?.attributes.warnings;
  if (!Array.isArray(value)) return [];
  return value.slice(0, 64).flatMap(item => {
    if (!item || typeof item !== 'object') return [];
    const record = item as Record<string, unknown>;
    const id = typeof record.id === 'string' ? record.id.trim() : '';
    const eventName = typeof record.event_name === 'string' ? record.event_name.trim() : '';
    if (!id || !eventName) return [];
    return [
      {
        id,
        provider,
        sourceName,
        eventName,
        degree: String(record.degree ?? '').trim(),
        probability: String(record.probability ?? '').trim(),
        validFrom: typeof record.valid_from === 'string' ? record.valid_from : undefined,
        validTo: typeof record.valid_to === 'string' ? record.valid_to : undefined,
        publishedAt: typeof record.published_at === 'string' ? record.published_at : undefined,
        regions: Array.isArray(record.regions) ? record.regions.map(String) : [],
        content: typeof record.content === 'string' ? record.content : '',
        comment: typeof record.comment === 'string' ? record.comment : '',
        office: typeof record.office === 'string' ? record.office : '',
        locallyApplicable: record.locally_applicable === true,
      },
    ];
  });
}

function externalObservationsAttribute(entity: EntitySnapshot | undefined): ExternalObservationView[] {
  const value = entity?.attributes.observations;
  if (!Array.isArray(value)) return [];
  return value.slice(0, 64).flatMap(item => {
    if (!item || typeof item !== 'object') return [];
    const record = item as Record<string, unknown>;
    const id = typeof record.id === 'string' ? record.id.trim() : '';
    const hazardType = typeof record.hazard_type === 'string' ? record.hazard_type.trim() : '';
    if (!id || !hazardType) return [];
    return [
      {
        id,
        hazardType,
        providerLevel: String(record.provider_level ?? '').trim(),
        observedAt: typeof record.observed_at === 'string' ? record.observed_at : undefined,
        validTo: typeof record.valid_to === 'string' ? record.valid_to : undefined,
        displayValue: String(record.display_value ?? '').trim(),
        displayUnit: String(record.display_unit ?? '').trim(),
      },
    ];
  });
}

function temperatureRoomName(
  sourceEntity: EntitySnapshot,
  lowThresholdEntity: EntitySnapshot | undefined,
  highThresholdEntity: EntitySnapshot | undefined
): string {
  for (const entity of [sourceEntity, lowThresholdEntity, highThresholdEntity]) {
    const areaName = stringAttribute(entity, 'area_name');
    if (areaName) return areaName;
  }
  for (const thresholdEntity of [lowThresholdEntity, highThresholdEntity]) {
    const configuredName = stringAttribute(thresholdEntity, 'friendly_name');
    const roomMatch = configuredName.match(/[—–]\s*([^—–]+)$/);
    if (roomMatch?.[1]) return roomMatch[1].trim();
  }
  const sourceName = stringAttribute(sourceEntity, 'friendly_name');
  return sourceName || 'Lokalizacja niepodana';
}

function localizedTechnicalName(value: string, fallback: string): string {
  const normalized = normalizeState(value).replace(/_/g, '');
  const labels: Record<string, string> = {
    riskytemperature: 'Niebezpieczna temperatura',
    riskytemperatureforecast: 'Ryzyko niebezpiecznej temperatury',
    safetydooropentimeout: 'Zbyt długo otwarte wejście',
    externalweatherexposure: 'Narażenie domu na pogodę',
    outdoorairqualityexposure: 'Narażenie na zanieczyszczone powietrze',
    externalhazarddataunavailable: 'Brak danych o warunkach zewnętrznych',
    externaldataunavailable: 'Problem z danymi zewnętrznymi',
    inputmonitoringunavailable: 'Problem z monitorowanymi wejściami',
  };
  return labels[normalized] ?? localizedRoomName(value, fallback);
}

function localizedRoomName(value: string, fallback: string): string {
  const normalized = normalizeState(value).replace(/_/g, '');
  const labels: Record<string, string> = {
    bedroom: 'Sypialnia',
    entrance: 'Wejście',
    garage: 'Garaż',
    kidsroom: 'Pokój dziecięcy',
    kitchen: 'Kuchnia',
    livingroom: 'Salon',
    office: 'Biuro',
    upperbathroom: 'Łazienka na piętrze',
    safetyapphealth: 'Kondycja usługi',
    danepogodoweopenmeteo: 'Dane pogodowe Open-Meteo',
    jakoscpowietrzaopenmeteo: 'Jakość powietrza Open-Meteo',
  };
  return labels[normalized] ?? fallback;
}

function splitLocations(value: unknown): string[] {
  if (Array.isArray(value)) {
    return value
      .map(String)
      .map(item => item.trim())
      .filter(Boolean);
  }
  if (typeof value !== 'string') return [];
  return value
    .split(',')
    .map(item => item.trim())
    .filter(Boolean);
}

function numericState(value: unknown): number | null {
  if (typeof value !== 'number' && typeof value !== 'string') return null;
  if (typeof value === 'string' && value.trim() === '') return null;
  const numberValue = Number(value);
  return Number.isFinite(numberValue) ? numberValue : null;
}

function isSafetyRateEntity(entityId: string, entity: EntitySnapshot): boolean {
  if (!entityId.endsWith('_rate') || entityId.endsWith('_rateofrate')) return false;
  const unit = stringAttribute(entity, 'unit_of_measurement');
  const attribution = stringAttribute(entity, 'attribution');
  return unit === '°C/min' || attribution === 'Data provided by SafetyFunction';
}

function latestTimestamp(...timestamps: Array<string | undefined>): string | undefined {
  return timestamps
    .filter((timestamp): timestamp is string => Boolean(timestamp))
    .sort((left, right) => timestampValue(right) - timestampValue(left))[0];
}

function timestampValue(timestamp?: string): number {
  if (!timestamp) return 0;
  const value = Date.parse(timestamp);
  return Number.isNaN(value) ? 0 : value;
}

function elapsedSeconds(timestamp: string): number {
  const value = timestampValue(timestamp);
  return value === 0 ? 0 : Math.max(0, Math.floor((Date.now() - value) / 1000));
}

function activityCategory(entityId: string): ActivityItem['category'] {
  if (entityId.startsWith(FAULT_PREFIX)) return 'fault';
  if (entityId.startsWith(RECOVERY_PREFIX)) return 'recovery';
  return 'system';
}

function parseSystemLevel(value: unknown): number | null {
  const normalized = normalizeState(value);
  if (normalized === 'safe') return 0;
  if (normalized in SYSTEM_LEVEL_BY_STATE) return SYSTEM_LEVEL_BY_STATE[normalized];
  const level = Number(normalized.replace(/^level_/, ''));
  return Number.isInteger(level) && level >= 0 && level <= 4 ? level : null;
}

function polishCount(value: number, singular: string, plural: string, pluralGenitive: string): string {
  if (value === 1) return singular;
  const lastTwo = value % 100;
  const last = value % 10;
  if (last >= 2 && last <= 4 && !(lastTwo >= 12 && lastTwo <= 14)) return plural;
  return pluralGenitive;
}
