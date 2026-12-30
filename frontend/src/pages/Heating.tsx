import { useState } from 'react';
import { Link } from 'react-router-dom';
import EntityDetailsDialog from '../components/EntityDetailsDialog';
import StatusBadge from '../components/StatusBadge';
import { getHeatingSystems, getRetainedHeatingEvidence, type HeatingRuleView, type HeatingSystemView } from '../domain/heating';
import type { StatusTone } from '../domain/safety';
import { useSafetyEntities } from '../hooks/useSafetyEntities';
import './Heating.css';

const statuses: Record<string, { label: string; tone: StatusTone }> = {
  NOT_EVALUATED: { label: 'Jeszcze nie oceniono', tone: 'muted' },
  PASS: { label: 'Prawidłowo', tone: 'safe' },
  PENDING_FAILURE: { label: 'Potwierdzanie nieprawidłowości', tone: 'warning' },
  FAIL: { label: 'Wykryto nieprawidłowość', tone: 'warning' },
  PENDING_RECOVERY: { label: 'Potwierdzanie poprawy', tone: 'warning' },
  UNEVALUABLE: { label: 'Brak danych do oceny', tone: 'muted' },
  INHIBITED: { label: 'Ocena wstrzymana', tone: 'muted' },
  NOT_APPLICABLE: { label: 'Brak potrzeby tej kontroli', tone: 'muted' },
};

const pathNames: Record<string, string> = {
  need: 'Potrzeba ogrzewania i żądanie sterownika',
  response: 'Odpowiedź kotła',
  output: 'Temperatura zasilania',
  delivery: 'Dostarczanie ciepła do pomieszczeń',
  supervision: 'Nadzór źródeł',
  device_status: 'Kody urządzenia',
};

const pathStates: Record<string, string> = {
  observed: 'Dane dostępne',
  excluded: 'Poza zakresem',
  unavailable: 'Brak danych do oceny',
  evidence_missing: 'Brakuje kwalifikacji źródeł',
};

type Selection = { entityId: string; incidentId?: string };
const configurationRoute = '/configuration/components/heating';
const numberFormat = new Intl.NumberFormat('pl', { maximumFractionDigits: 1 });

function measurement(value: number | undefined, unit: string): string {
  return value === undefined ? 'Nieznane' : `${numberFormat.format(value)} ${unit}`;
}

function temperatureStyle(celsius: number | undefined) {
  if (celsius === undefined) return undefined;

  const warmPercent = ((Math.min(70, Math.max(15, celsius)) - 15) / (70 - 15)) * 100;
  return { color: `color-mix(in oklab, #6fb5ff, #ff7c84 ${warmPercent}%)` };
}

function HeatingRule({ rule, available, select }: { rule: HeatingRuleView; available: boolean; select: (selection: Selection) => void }) {
  const status = statuses[rule.status] ?? statuses.UNEVALUABLE;
  const showDetails = rule.contributors.some(
    row => [row.measured, row.target, row.originalTarget, row.elapsed, row.remaining].some(value => value !== undefined) || row.incidentId
  );
  return (
    <li className='heating-rule'>
      <div className='heating-rule-heading'>
        <h5>{rule.name}</h5>
        <StatusBadge tone={status.tone}>{rule.informational && rule.active ? 'Wymaga uwagi' : status.label}</StatusBadge>
      </div>
      {rule.active && (
        <p className='heating-rule-note'>
          {available
            ? rule.informational
              ? 'Informacja nadal aktualna'
              : 'Usterka nadal aktywna'
            : 'Aktywna w ostatnim zapamiętanym stanie'}
        </p>
      )}
      {rule.reasons.length > 0 && <p className='heating-rule-reason'>{rule.reasons.join(', ')}</p>}
      {showDetails && (
        <details className='heating-details'>
          <summary>Pomiary i czas oceny</summary>
          {rule.contributors.map(row => (
            <section key={row.id} className='heating-contributor'>
              {row.room && <h6>{row.room}</h6>}
              <dl className='heating-facts'>
                {(
                  [
                    ['Pomiar', row.measured, '°C'],
                    ['Cel bieżący', row.target, '°C'],
                    ['Cel odniesienia', row.originalTarget, '°C'],
                    ['Czas od początku', row.elapsed, 's'],
                    ['Pozostały budżet', row.remaining, 's'],
                  ] as const
                ).map(([label, value, unit]) => (
                  <div key={label}>
                    <dt>{label}</dt>
                    <dd style={unit === '°C' ? temperatureStyle(value) : undefined}>{measurement(value, unit)}</dd>
                  </div>
                ))}
              </dl>
              {row.reason && <p>{row.reason}</p>}
              {row.faultId && row.incidentId && (
                <button
                  type='button'
                  className='heating-action'
                  onClick={() => select({ entityId: `sensor.fault_${row.faultId?.toLowerCase()}`, incidentId: row.incidentId })}
                >
                  Pokaż próby powiadomienia
                </button>
              )}
            </section>
          ))}
        </details>
      )}
      {rule.omitted > 0 && <p className='heating-rule-reason'>Pominięto wyniki ({rule.omitted})</p>}
    </li>
  );
}

function HeatingSystem({ system, select }: { system: HeatingSystemView; select: (selection: Selection) => void }) {
  const currentRules = system.rules
    .filter(rule => rule.active || (system.available && rule.status !== 'DISABLED'))
    .sort((left, right) => Number(right.active) - Number(left.active));
  const inactiveRules = system.available ? system.rules.filter(rule => !rule.active && rule.status === 'DISABLED') : [];
  const diagnosticOnly = currentRules.length === 1 && currentRules[0].admission === 'diagnostic_only' && inactiveRules.length > 0;
  return (
    <article className='heating-system panel'>
      <header className='heating-system-header'>
        <div className='heating-system-title'>
          <h3>{system.name}</h3>
          <StatusBadge tone={system.available ? 'info' : 'muted'}>{system.coverage}</StatusBadge>
        </div>
        <dl className='heating-facts heating-overview'>
          <div>
            <dt>Stan monitoringu</dt>
            <dd>{system.health}</dd>
          </div>
          <div>
            <dt>Faza pracy kotła</dt>
            <dd>{system.phase}</dd>
          </div>
        </dl>
        {diagnosticOnly && (
          <p className='heating-scope'>Działa nadzór źródeł danych. Ocena pracy kotła i dostarczania ciepła wymaga kwalifikacji źródeł.</p>
        )}
      </header>
      <div className='heating-system-body'>
        <section>
          <h4>Kontrole</h4>
          {!system.available && <p className='heating-scope'>Ocena czeka na dane z aktualnego uruchomienia.</p>}
          {currentRules.length > 0 && (
            <ul className='heating-rule-list'>
              {currentRules.map((rule, index) => (
                <HeatingRule key={index} rule={rule} available={system.available} select={select} />
              ))}
            </ul>
          )}
          {inactiveRules.length > 0 && (
            <details className='heating-details heating-inactive'>
              <summary>Kontrole poza bieżącym nadzorem ({inactiveRules.length})</summary>
              <ul className='heating-exclusions'>
                {inactiveRules.map((rule, index) => (
                  <li key={index}>
                    <strong>{rule.name}</strong>
                    <span>{rule.admission === 'evidence_missing' ? 'Brakuje kwalifikacji źródeł' : 'Wyłączona w wybranym profilu'}</span>
                  </li>
                ))}
              </ul>
              <Link className='heating-action' to={configurationRoute}>
                Otwórz konfigurację ogrzewania
              </Link>
            </details>
          )}
        </section>
        <section>
          <h4>Odczyty źródeł</h4>
          {system.inputs.length > 0 ? (
            <dl className='heating-readings'>
              {system.inputs.map((input, index) => (
                <div key={index}>
                  <dt>{input.name}</dt>
                  <dd className='heating-value' style={temperatureStyle(input.temperatureCelsius)}>
                    {input.value}
                  </dd>
                  <dd className='heating-source'>{input.sourceName}</dd>
                  <dd className='heating-quality'>
                    {input.quality}
                    {input.ageSeconds !== undefined && ` · Wiek próbki: ${measurement(input.ageSeconds, 's')}`}
                  </dd>
                </div>
              ))}
            </dl>
          ) : (
            <p className='heating-scope'>Brak odczytów źródeł.</p>
          )}
          {system.omittedInputs > 0 && <p>Pominięto odczyty ({system.omittedInputs})</p>}
        </section>
        {Object.keys(system.paths).length > 0 && (
          <details className='heating-details'>
            <summary>Zakres monitoringu</summary>
            <dl className='heating-facts'>
              {Object.entries(system.paths).map(([path, value]) => (
                <div key={path}>
                  <dt>{pathNames[path] ?? path}</dt>
                  <dd>{pathStates[value] ?? 'Brak danych do oceny'}</dd>
                </div>
              ))}
            </dl>
          </details>
        )}
        <div className='heating-footer'>
          <button type='button' className='heating-action' onClick={() => select({ entityId: system.entityId })}>
            Otwórz szczegóły encji
          </button>
          <Link className='heating-action' to={configurationRoute}>
            Konfiguracja ogrzewania
          </Link>
        </div>
      </div>
    </article>
  );
}

export default function Heating() {
  const { entities, connection } = useSafetyEntities();
  const connected = connection.ready && !connection.cannotConnect && connection.status === 'connected';
  const systems = getHeatingSystems(entities, connected);
  const { incidents: retained, unknown, unknownCached, omitted } = getRetainedHeatingEvidence(entities, connected);
  const [selection, setSelection] = useState<Selection | null>(null);

  return (
    <div className='page-stack heating-page'>
      <h2 className='sr-only'>Ogrzewanie</h2>
      {(retained.length > 0 || unknown || omitted > 0) && (
        <section className='panel heating-retained'>
          <h3>Zachowane aktywne alarmy</h3>
          {unknown && <p>Stan poprzedniego alarmu ogrzewania wymaga sprawdzenia. Brakuje części zapisanych danych.</p>}
          {unknownCached && <p>Niepewność dotyczy ostatniego zapamiętanego stanu.</p>}
          {omitted > 0 && <p>Pominięto szczegóły zachowanych alarmów ({omitted}).</p>}
          <ul className='heating-retained-list'>
            {retained.map(incident => (
              <li key={`${incident.faultId}-${incident.incidentId}-${incident.installation}-${incident.room ?? ''}`}>
                <button
                  type='button'
                  className='heating-action'
                  onClick={() =>
                    setSelection({ entityId: `sensor.fault_${incident.faultId.toLowerCase()}`, incidentId: incident.incidentId })
                  }
                >
                  {String(entities[`sensor.fault_${incident.faultId.toLowerCase()}`]?.attributes.friendly_name ?? incident.faultId)}
                </button>
                <span>
                  {incident.installation}
                  {incident.room ? ` · ${incident.room}` : ''}
                  {incident.cached ? ' · ostatni zapamiętany stan' : ''}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
      {systems.length === 0 && (
        <section className='panel'>
          <h3>{connected ? 'Brak skonfigurowanego monitoringu ogrzewania' : 'Brak bieżących danych ogrzewania'}</h3>
          <p>{connected ? 'Przypisz wejścia instalacji w konfiguracji monitora.' : 'Oczekiwanie na połączenie z Home Assistant.'}</p>
          {connected && (
            <Link className='heating-action' to={configurationRoute}>
              Konfiguracja ogrzewania
            </Link>
          )}
        </section>
      )}
      {systems.map(system => (
        <HeatingSystem key={system.entityId} system={system} select={setSelection} />
      ))}
      <EntityDetailsDialog
        entityId={selection?.entityId ?? null}
        heatingIncidentId={selection?.incidentId}
        entities={entities}
        onClose={() => setSelection(null)}
      />
    </div>
  );
}
