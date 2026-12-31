import { useState } from 'react';
import EntityDetailsDialog from '../components/EntityDetailsDialog';
import HelpTooltip from '../components/HelpTooltip';
import StatusBadge from '../components/StatusBadge';
import { getHeatingSystems, getRetainedHeatingEvidence } from '../domain/heating';
import { type StatusTone } from '../domain/safety';
import { useSafetyEntities } from '../hooks/useSafetyEntities';

const statuses: Record<string, { label: string; tone: StatusTone }> = {
  NOT_EVALUATED: { label: 'Jeszcze nie oceniono', tone: 'muted' },
  PASS: { label: 'Bez wykrytej nieprawidłowości', tone: 'safe' },
  PENDING_FAILURE: { label: 'Potwierdzanie nieprawidłowości', tone: 'warning' },
  FAIL: { label: 'Wykryto nieprawidłowość', tone: 'warning' },
  PENDING_RECOVERY: { label: 'Potwierdzanie poprawy', tone: 'warning' },
  UNEVALUABLE: { label: 'Brak danych do oceny', tone: 'muted' },
  INHIBITED: { label: 'Ocena wstrzymana', tone: 'muted' },
  NOT_APPLICABLE: { label: 'Brak potrzeby tej kontroli', tone: 'muted' },
  DISABLED: { label: 'Kontrola niewłączona', tone: 'muted' },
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
  evidence_missing: 'Brak udokumentowanej kwalifikacji',
};

function measurement(value: number | undefined, unit: string): string {
  return value === undefined ? 'Nieznane' : `${new Intl.NumberFormat('pl', { maximumFractionDigits: 1 }).format(value)} ${unit}`;
}

export default function Heating() {
  const { entities, connection } = useSafetyEntities();
  const connected = connection.ready && !connection.cannotConnect && connection.status === 'connected';
  const systems = getHeatingSystems(entities, connected);
  const {
    incidents: retained,
    unknown: retainedUnknown,
    unknownCached,
    omitted: retainedOmitted,
  } = getRetainedHeatingEvidence(entities, connected);
  const [selection, setSelection] = useState<{ entityId: string; incidentId?: string } | null>(null);
  return (
    <div className='page-stack'>
      <section className='page-introduction'>
        <div>
          <span className='section-kicker'>Nadzór ogrzewania</span>
          <h2 className='label-with-help'>
            Ogrzewanie
            <HelpTooltip
              label='Zakres nadzoru ogrzewania'
              text='Lista reguł pokazuje, które kontrole są włączone i które mają dane do oceny. Ocena dostępności wejść jest odrębna od kontroli pracy ogrzewania.'
            />
          </h2>
        </div>
      </section>
      {(retained.length > 0 || retainedUnknown || retainedOmitted > 0) && (
        <section className='panel'>
          <h3>Zachowane aktywne alarmy</h3>
          {retainedUnknown && <p>Stan poprzedniego alarmu ogrzewania wymaga sprawdzenia. Brakuje części zapisanych danych.</p>}
          {unknownCached && <p>Niepewność dotyczy ostatniego zapamiętanego stanu.</p>}
          {retainedOmitted > 0 && <p>Pominięto szczegóły zachowanych alarmów ({retainedOmitted}).</p>}
          <ul>
            {retained.map(incident => (
              <li key={`${incident.faultId}-${incident.incidentId}-${incident.installation}-${incident.room ?? ''}`}>
                <button
                  className='text-link'
                  onClick={() =>
                    setSelection({ entityId: `sensor.fault_${incident.faultId.toLowerCase()}`, incidentId: incident.incidentId })
                  }
                >
                  {String(entities[`sensor.fault_${incident.faultId.toLowerCase()}`]?.attributes.friendly_name ?? incident.faultId)}
                </button>
                <span>
                  {' '}
                  · {incident.installation}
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
        </section>
      )}
      {systems.map(system => (
        <section className='panel' key={system.entityId}>
          <div className='section-heading'>
            <div>
              <h3>{system.name}</h3>
              <p>{system.phase}</p>
              <p>{system.health}</p>
            </div>
            <StatusBadge tone={system.available ? 'warning' : 'muted'}>{system.coverage}</StatusBadge>
          </div>
          <button className='text-link' onClick={() => setSelection({ entityId: system.entityId })}>
            Szczegóły diagnostyczne
          </button>
          {Object.keys(system.paths).length > 0 && (
            <dl>
              {Object.entries(system.paths).map(([path, value]) => (
                <div key={path}>
                  <dt>{pathNames[path] ?? path}</dt>
                  <dd>{pathStates[value] ?? 'Brak danych do oceny'}</dd>
                </div>
              ))}
            </dl>
          )}
          <h4>Wejścia</h4>
          <div className='table-scroll'>
            <table>
              <thead>
                <tr>
                  <th>Wielkość</th>
                  <th>Źródło</th>
                  <th>Wartość</th>
                  <th>Jakość danych</th>
                  <th>Wiek odczytu</th>
                </tr>
              </thead>
              <tbody>
                {system.inputs.map((input, index) => (
                  <tr key={index}>
                    <td>{input.name}</td>
                    <td>{input.sourceName}</td>
                    <td>{input.value}</td>
                    <td>{input.quality}</td>
                    <td>{measurement(input.ageSeconds, 's')}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
          {system.omittedInputs > 0 && <p>Pominięto odczyty ({system.omittedInputs})</p>}
          <h4>Zakres kontroli</h4>
          <div className='table-scroll'>
            <table>
              <thead>
                <tr>
                  <th>Kontrola</th>
                  <th>Wynik</th>
                  <th>Informacja</th>
                </tr>
              </thead>
              <tbody>
                {system.rules.map((rule, index) => {
                  const status = statuses[rule.status] ?? statuses.UNEVALUABLE;
                  return (
                    <tr key={index}>
                      <td>
                        {rule.name}
                        {rule.active && (
                          <small>
                            {' '}
                            ·{' '}
                            {system.available
                              ? rule.informational
                                ? 'Informacja nadal aktualna'
                                : 'Usterka nadal aktywna'
                              : 'Aktywna w ostatnim zapamiętanym stanie'}
                          </small>
                        )}
                      </td>
                      <td>
                        <StatusBadge tone={status.tone}>{rule.informational && rule.active ? 'Wymaga uwagi' : status.label}</StatusBadge>
                      </td>
                      <td>
                        {rule.reasons.join(', ')}
                        {rule.contributors.some(
                          row => row.measured !== undefined || row.target !== undefined || row.remaining !== undefined || row.incidentId
                        ) && (
                          <details>
                            <summary>Pomiary i czas oceny</summary>
                            {rule.contributors.map(row => (
                              <dl key={row.id}>
                                {row.room && (
                                  <div>
                                    <dt>Pomieszczenie</dt>
                                    <dd>{row.room}</dd>
                                  </div>
                                )}
                                <div>
                                  <dt>Pomiar</dt>
                                  <dd>{measurement(row.measured, '°C')}</dd>
                                </div>
                                <div>
                                  <dt>Cel bieżący</dt>
                                  <dd>{measurement(row.target, '°C')}</dd>
                                </div>
                                <div>
                                  <dt>Cel odniesienia</dt>
                                  <dd>{measurement(row.originalTarget, '°C')}</dd>
                                </div>
                                <div>
                                  <dt>Czas od początku</dt>
                                  <dd>{measurement(row.elapsed, 's')}</dd>
                                </div>
                                <div>
                                  <dt>Pozostały budżet</dt>
                                  <dd>{measurement(row.remaining, 's')}</dd>
                                </div>
                                {row.reason && (
                                  <div>
                                    <dt>Powód wyniku</dt>
                                    <dd>{row.reason}</dd>
                                  </div>
                                )}
                                {row.faultId && row.incidentId && (
                                  <div>
                                    <dt>Alarm</dt>
                                    <dd>
                                      <button
                                        className='text-link'
                                        onClick={() =>
                                          setSelection({
                                            entityId: `sensor.fault_${row.faultId?.toLowerCase()}`,
                                            incidentId: row.incidentId,
                                          })
                                        }
                                      >
                                        Pokaż próby powiadomienia
                                      </button>
                                    </dd>
                                  </div>
                                )}
                              </dl>
                            ))}
                          </details>
                        )}
                        {rule.omitted > 0 && <small>Pominięto wyniki ({rule.omitted})</small>}
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        </section>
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
