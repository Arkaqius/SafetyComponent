import { useEffect, useMemo, useState } from 'react';
import { useHass } from '@hakit/core';
import {
  LEVEL_PRESENTATION,
  compareFaultPriority,
  faultNeedsAttention,
  formatRelativeTime,
  localizedEntityState,
  recoveriesForFault,
  recoveryNeedsAttention,
  type FaultStatus,
  type FaultView,
  type RecoveryView,
  type StatusTone,
} from '../domain/safety';
import Icon from './Icon';
import FreezeFrame from './FreezeFrame';
import HelpTooltip from './HelpTooltip';
import StatusBadge from './StatusBadge';
import { notificationAcknowledgementEvent } from '../domain/notificationHistory';
import RecoveryActionCard from './RecoveryActionCard';

type FaultFilter = 'attention' | 'active' | 'shadowed' | 'all';

interface FaultSectionProps {
  faults: FaultView[];
  recoveries?: RecoveryView[];
  acknowledgedTags?: ReadonlySet<string>;
  compact?: boolean;
  starting?: boolean;
  onSelectEntity?: (entityId: string) => void;
}

const statusPresentation: Record<FaultStatus, { label: string; tone: StatusTone }> = {
  not_evaluated: { label: 'Nieoceniona', tone: 'muted' },
  pass: { label: 'Warunek ustąpił', tone: 'safe' },
  pending_failure: { label: 'Potwierdzanie zagrożenia', tone: 'warning' },
  fail: { label: 'Zagrożenie potwierdzone', tone: 'danger' },
  pending_recovery: { label: 'Potwierdzanie ustąpienia', tone: 'warning' },
  unevaluable: { label: 'Brak wiarygodnej oceny', tone: 'warning' },
  inhibited: { label: 'Czasowo wyłączona', tone: 'warning' },
  disabled: { label: 'Wyłączona', tone: 'muted' },
  unavailable: { label: 'Niedostępna', tone: 'muted' },
  unknown: { label: 'Nieznana', tone: 'muted' },
};

const filters: Array<{ value: FaultFilter; label: string }> = [
  { value: 'attention', label: 'Wymagające uwagi' },
  { value: 'active', label: 'Aktywne' },
  { value: 'shadowed', label: 'Przesłonięte' },
  { value: 'all', label: 'Wszystkie' },
];

export default function FaultSection({
  acknowledgedTags = new Set(),
  faults,
  recoveries = [],
  compact = false,
  starting = false,
  onSelectEntity,
}: FaultSectionProps) {
  const [filter, setFilter] = useState<FaultFilter>('attention');
  const [query, setQuery] = useState('');

  const filteredFaults = useMemo(() => {
    const normalizedQuery = query.trim().toLocaleLowerCase('pl');
    return faults
      .filter(fault => {
        // Battery readings without an active alarm belong in System Health.
        if (fault.entityId.startsWith('sensor.fault_remotebatterylow') && fault.active !== true && fault.latched !== true) {
          return false;
        }
        const matchesFilter =
          filter === 'all' ||
          (filter === 'active' && fault.active) ||
          (filter === 'shadowed' && fault.shadowedBy.length > 0) ||
          (filter === 'attention' && faultNeedsAttention(fault));
        const matchesQuery =
          normalizedQuery.length === 0 ||
          [fault.name, fault.description, fault.entityId, ...fault.locations].join(' ').toLocaleLowerCase('pl').includes(normalizedQuery);
        return matchesFilter && matchesQuery;
      })
      .sort(compareFaultPriority);
  }, [faults, filter, query]);

  const activeCount = faults.filter(fault => fault.active === true && fault.level !== 4).length;
  const informationCount = faults.filter(fault => fault.active === true && fault.level === 4).length;

  return (
    <section className='panel fault-panel'>
      <div className='panel-header'>
        <div>
          <h2 className='label-with-help'>
            Zdarzenia i stan oceny{' '}
            <HelpTooltip
              label='Poziomy i stany zdarzeń'
              text='L1/L2 oznaczają zagrożenia, L3/L4 usterki. Najpierw pokazujemy zagrożenia według poziomu, a diagnostykę na końcu. Przesłonięcie lub potwierdzenie powiadomienia nie oznacza ustąpienia zdarzenia.'
            />
          </h2>
        </div>
        <span className={`count-badge${activeCount > 0 ? ' count-badge-alert' : ''}`}>
          {starting && activeCount === 0 ? 'Rozruch' : activeCount === 1 ? '1 aktywne' : `${activeCount} aktywnych`}
        </span>
        {informationCount > 0 && (
          <StatusBadge tone='info'>{informationCount === 1 ? '1 informacja' : `${informationCount} informacji`}</StatusBadge>
        )}
      </div>

      {!compact && (
        <div className='filter-row' role='group' aria-label='Filtr usterek'>
          {filters.map(item => (
            <button
              aria-pressed={filter === item.value}
              className={`filter-button${filter === item.value ? ' filter-button-active' : ''}`}
              key={item.value}
              onClick={() => setFilter(item.value)}
              type='button'
            >
              {item.label}
            </button>
          ))}
        </div>
      )}

      {!compact && (
        <label className='search-field'>
          <span className='sr-only'>Szukaj usterek</span>
          <Icon name='alert' size={17} />
          <input
            onChange={event => setQuery(event.target.value)}
            placeholder='Szukaj po nazwie, lokalizacji lub encji…'
            type='search'
            value={query}
          />
        </label>
      )}

      <div aria-live='polite' className='fault-list'>
        {filteredFaults.length > 0 ? (
          filteredFaults.map(fault => (
            <FaultCard
              acknowledged={acknowledgedTags.has(fault.notificationTag)}
              compact={compact}
              fault={fault}
              recoveries={recoveriesForFault(fault, recoveries).filter(recoveryNeedsAttention)}
              key={fault.entityId}
              onSelectEntity={onSelectEntity}
            />
          ))
        ) : (
          <div className='empty-state'>
            <div className='empty-state-icon'>
              <Icon name='shield' size={28} />
            </div>
            <strong>
              {starting ? 'Rozruch monitoringu' : faults.length === 0 ? 'Brak danych o zdarzeniach' : 'Brak zdarzeń w tym widoku'}
            </strong>
            <p>
              {starting
                ? 'Oceny diagnostyczne pojawią się po zebraniu danych.'
                : faults.length === 0
                  ? 'Brak danych o usterkach z Home Assistanta.'
                  : 'System nie raportuje zdarzeń spełniających wybrany filtr.'}
            </p>
          </div>
        )}
      </div>
    </section>
  );
}

function FaultCard({
  acknowledged,
  compact,
  fault,
  recoveries,
  onSelectEntity,
}: {
  acknowledged: boolean;
  compact: boolean;
  fault: FaultView;
  recoveries: RecoveryView[];
  onSelectEntity?: (entityId: string) => void;
}) {
  const level = fault.level ? LEVEL_PRESENTATION[fault.level] : undefined;
  const status =
    fault.level === 4 && ['fail', 'pending_failure', 'pending_recovery', 'unevaluable'].includes(fault.status)
      ? {
          label:
            fault.status === 'fail'
              ? 'Usterka informacyjna potwierdzona'
              : statusPresentation[fault.status].label.replace('zagrożenia', 'informacji'),
          tone: 'info' as const,
        }
      : (fault.level === 3 || fault.level === 4) && fault.status === 'fail'
        ? { label: 'Usterka potwierdzona', tone: 'warning' as const }
        : (fault.level === 3 || fault.level === 4) && fault.status === 'pending_failure'
          ? { label: 'Potwierdzanie usterki', tone: 'warning' as const }
          : statusPresentation[fault.status];
  const cardTone = fault.active === true || fault.latched === true ? (level?.tone ?? 'danger') : status.tone;
  const connection = useHass(store => store.connection);
  const connected = useHass(store => store.connectionStatus === 'connected' && store.ready);
  const [submitting, setSubmitting] = useState(false);
  const [submitted, setSubmitted] = useState(false);
  const [error, setError] = useState('');
  const canAcknowledge =
    fault.active && fault.shadowedBy.length === 0 && Boolean(fault.notificationTag) && Boolean(fault.level && fault.level <= 3);

  useEffect(() => {
    if (!acknowledged) setSubmitted(false);
  }, [acknowledged, fault.notificationTag]);

  const acknowledgeFault = async (): Promise<void> => {
    if (!connection || !connected || !fault.notificationTag) {
      setError('Brak połączenia z Home Assistantem.');
      return;
    }
    setSubmitting(true);
    setError('');
    try {
      await connection.sendMessagePromise<unknown>(notificationAcknowledgementEvent(fault.notificationTag));
      setSubmitted(true);
    } catch {
      setError('Nie udało się wysłać potwierdzenia. Spróbuj ponownie.');
    } finally {
      setSubmitting(false);
    }
  };

  return (
    <details
      className={`fault-card fault-${cardTone}`}
      data-entity-id={fault.entityId}
      open={compact ? undefined : fault.active === true || fault.latched === true}
    >
      <summary>
        <span className='fault-card-icon'>
          <Icon name='alert' size={20} />
        </span>
        <span className='fault-card-title'>
          <strong>{fault.name}</strong>
          <small>{fault.locations.length > 0 ? fault.locations.join(' · ') : 'Brak przypisanej lokalizacji'}</small>
        </span>
        <StatusBadge tone={fault.category === 'H' ? 'danger' : fault.category === 'D' ? 'info' : 'muted'}>
          {fault.category === 'H' ? 'Zagrożenie H' : fault.category === 'D' ? 'Diagnostyka D' : 'Brak kategorii'}
        </StatusBadge>
        {level && <span className={`level-chip status-${level.tone}`}>{level.shortLabel}</span>}
        {fault.active === true && (
          <StatusBadge tone={level?.tone ?? 'danger'}>{fault.level === 4 ? 'Do sprawdzenia' : 'Aktywna'}</StatusBadge>
        )}
        {fault.active === false && <StatusBadge tone='muted'>Nieaktywna</StatusBadge>}
        {fault.latched && <StatusBadge tone='critical'>Zatrzaśnięta</StatusBadge>}
        {fault.shadowedBy.length > 0 && <StatusBadge tone='warning'>Przesłonięta</StatusBadge>}
        <StatusBadge tone={status.tone}>{status.label}</StatusBadge>
        <Icon className='details-chevron' name='chevron' size={17} />
      </summary>
      <div className='fault-card-details'>
        <p>
          {fault.description ||
            (fault.level === 4
              ? 'Informacja do sprawdzenia. Nie oznacza bieżącej awarii systemu.'
              : 'Brak dodatkowego opisu dla tej usterki.')}
        </p>
        {(Boolean(fault.retainedHeating?.length) || fault.retainedHeatingUnknown) && (
          <div>
            <p>{connected ? 'Zachowany alarm ogrzewania' : 'Zachowany alarm ogrzewania · ostatni zapamiętany stan'}</p>
            {fault.retainedHeatingUnknown && <p>Brakuje danych potrzebnych do rozpoznania poprzedniego alarmu.</p>}
            {!!fault.retainedHeating?.length && (
              <ul>
                {fault.retainedHeating.map(item => (
                  <li key={JSON.stringify([item.incidentId, item.installation, item.room])}>
                    {item.installation}
                    {item.room ? ` · ${item.room}` : ''}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}
        {fault.entityId === 'sensor.fault_riskytemperatureforecast' && (
          <p>
            Prognoza wykorzystuje temperaturę i tempo jej zmian. Przewidywane przekroczenie progu może wystąpić, gdy aktualna temperatura
            jest jeszcze w normie. „Brak wiarygodnej oceny” oznacza, że system nie ma poprawnych danych do prognozy; sprawdź osobno status
            aktywacji usterki.
          </p>
        )}
        <dl className='details-grid'>
          <div>
            <dt>Poziom</dt>
            <dd>{level?.label ?? 'Nie podano'}</dd>
          </div>
          <div>
            <dt>Stan</dt>
            <dd>{fault.level === 4 ? status.label : localizedEntityState(fault.entityId, fault.state)}</dd>
          </div>
          <div>
            <dt>Kategoria</dt>
            <dd>
              {fault.category === 'H'
                ? 'H — warunek zagrożenia'
                : fault.category === 'D'
                  ? fault.level === 4
                    ? 'D — informacja diagnostyczna'
                    : 'D — utrata diagnostyki lub pokrycia'
                  : 'Nie podano'}
            </dd>
          </div>
          <div>
            <dt>Aktywacja</dt>
            <dd>{fault.active === null ? 'Nieznana' : fault.active ? 'Aktywna' : 'Nieaktywna'}</dd>
          </div>
          <div>
            <dt>Podtrzymanie alarmu</dt>
            <dd>{fault.latched === null ? 'Brak danych' : fault.latched ? 'Aktywny — wymaga poprawnego resetu' : 'Nieaktywny'}</dd>
          </div>
          {fault.shadowedBy.length > 0 && (
            <div>
              <dt>Przesłonięta przez</dt>
              <dd>Inne aktywne warunki: {fault.shadowedBy.length}. Powiązania są dostępne w diagnostyce.</dd>
            </div>
          )}
          <div>
            <dt>Ostatnia zmiana</dt>
            <dd>{formatRelativeTime(fault.lastChanged)}</dd>
          </div>
        </dl>
        {fault.contributors.length > 0 && (
          <details className='fault-diagnostic-block'>
            <summary>Zaawansowana diagnostyka źródeł oceny</summary>
            <ul className='fault-contributor-list'>
              {fault.contributors.map(contributor => (
                <li className={fault.activeContributors.includes(contributor) ? 'fault-contributor-active' : ''} key={contributor}>
                  <code>{contributor}</code>
                  <span>{fault.activeContributors.includes(contributor) ? 'Aktywne źródło' : 'Powiązane źródło'}</span>
                </li>
              ))}
            </ul>
            {fault.shadowedBy.map(id => (
              <code key={id}>{id}</code>
            ))}
          </details>
        )}
        {fault.diagnosticData.freezeFrame && <FreezeFrame record={fault.diagnosticData.freezeFrame} />}
        {recoveries.length > 0 && (
          <section aria-label={`Działania dla ${fault.name}`} className='fault-diagnostic-block'>
            <strong>Zalecenia i działania</strong>
            <div className='recovery-list'>
              {recoveries.map(recovery => (
                <RecoveryActionCard key={recovery.proposalId} recovery={recovery} onSelectEntity={onSelectEntity} />
              ))}
            </div>
          </section>
        )}
        {canAcknowledge && (
          <div className='fault-acknowledgement'>
            <button
              className='fault-acknowledge-button'
              disabled={!connected || acknowledged || submitted || submitting}
              onClick={acknowledgeFault}
              type='button'
            >
              {acknowledged ? 'Potwierdzono' : submitted ? 'Potwierdzenie wysłane' : submitting ? 'Wysyłanie…' : 'Potwierdź powiadomienie'}
            </button>
            <small>Potwierdzenie wycisza ponowienia, ale nie usuwa aktywnej usterki.</small>
          </div>
        )}
        {error && <small className='recovery-error'>{error}</small>}
        <details className='technical-details'>
          <summary>Diagnostyka</summary>
          <details>
            <summary>Identyfikator techniczny usterki</summary>
            <code>{fault.entityId}</code>
          </details>
        </details>
        {onSelectEntity && (
          <button className='text-button fault-details-button' onClick={() => onSelectEntity(fault.entityId)} type='button'>
            Pełne szczegóły i historia <Icon name='history' size={15} />
          </button>
        )}
      </div>
    </details>
  );
}
