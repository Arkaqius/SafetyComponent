import type { ConfigurationMap } from '../userConfigurationApi';
import type { HeatingReadiness, SavedHeatingQualification } from '../domain/heatingQualification';

type Update = (path: string[], value: unknown) => void;

const readinessLabels: Record<HeatingReadiness, string> = {
  diagnostic_only: 'Tylko diagnostyka',
  evidence_reviewed: 'Zapisane odwołania do dowodów',
  evidence_missing: 'Brakuje dowodów kwalifikacji',
  invalid: 'Konfiguracja wymaga poprawy',
  excluded: 'Poza zakresem',
  unknown: 'Brak danych',
};

function map(value: unknown): ConfigurationMap {
  return value !== null && typeof value === 'object' && !Array.isArray(value) ? (value as ConfigurationMap) : {};
}

function text(value: unknown): string {
  return typeof value === 'string' ? value : '';
}

function InputField({ label, value, onChange }: { label: string; value: unknown; onChange: (value: string) => void }) {
  return (
    <label className='configuration-field'>
      <span>{label}</span>
      <input value={text(value)} onChange={event => onChange(event.target.value)} />
    </label>
  );
}

function BindingFields({ label, binding, update }: { label: string; binding: ConfigurationMap; update: Update }) {
  const timed = binding.freshness === 'source_timestamp';
  return (
    <details>
      <summary>{label}</summary>
      <div className='configuration-grid'>
        <InputField label='Encja źródłowa' value={binding.entity_id} onChange={value => update(['entity_id'], value)} />
        <InputField label='Atrybut wartości' value={binding.attribute} onChange={value => update(['attribute'], value || undefined)} />
        <label className='configuration-field'>
          <span>Rodzaj danych</span>
          <select value={text(binding.evidence_kind)} onChange={event => update(['evidence_kind'], event.target.value)}>
            <option value='measurement'>Pomiar</option>
            <option value='intent'>Żądanie lub nastawa</option>
            <option value='contact'>Dostępność</option>
          </select>
        </label>
        <InputField
          label='Grupa niezależności'
          value={binding.independence_group}
          onChange={value => update(['independence_group'], value)}
        />
        <label className='configuration-field'>
          <span>Źródło czasu obserwacji</span>
          <select
            value={timed ? 'source_timestamp' : 'availability_only'}
            onChange={event => {
              const value = event.target.value;
              if (value === 'availability_only') {
                update([], { ...binding, freshness: value, observed_at_attribute: undefined, observed_at_entity_id: undefined });
              } else {
                update(['freshness'], value);
              }
            }}
          >
            <option value='availability_only'>Tylko dostępność encji</option>
            <option value='source_timestamp'>Oryginalny czas próbki</option>
          </select>
        </label>
        {timed && (
          <>
            <InputField
              label='Encja czasu próbki'
              value={binding.observed_at_entity_id}
              onChange={value => update(['observed_at_entity_id'], value || undefined)}
            />
            <InputField
              label='Atrybut czasu próbki'
              value={binding.observed_at_attribute}
              onChange={value => update(['observed_at_attribute'], value || undefined)}
            />
            <label className='configuration-field'>
              <span>Maksymalny wiek próbki (s)</span>
              <input
                type='number'
                min={1}
                value={typeof binding.max_age_seconds === 'number' ? binding.max_age_seconds : ''}
                onChange={event => update(['max_age_seconds'], event.target.value === '' ? undefined : event.target.valueAsNumber)}
              />
            </label>
          </>
        )}
      </div>
    </details>
  );
}

export default function HeatingConfigurationFields({
  systems,
  saved,
  dirty,
  update,
}: {
  systems: ConfigurationMap;
  saved?: SavedHeatingQualification;
  dirty: boolean;
  update: Update;
}) {
  return (
    <>
      {saved?.truncated && <p>Część danych o zapisanej kwalifikacji została pominięta.</p>}
      {Object.keys(systems).length === 0 && (
        <p>
          Dodaj instalację i jej źródła w sekcji <code>installation.heating_systems</code> konfiguracji.
        </p>
      )}
      {Object.entries(systems).map(([systemKey, raw]) => {
        const system = map(raw);
        const savedSystem = saved?.systems[systemKey];
        const savedFingerprint = savedSystem?.profile === (system.profile ?? 'Diagnostic') ? savedSystem?.policyFingerprint : undefined;
        const qualification = map(system.qualification);
        const path = [systemKey];
        const bindings = [
          ...Object.entries(map(system.inputs)).map(([role, binding]) => ({ role, binding, path: ['inputs', role] })),
          ...Object.entries(map(system.rooms)).flatMap(([room, rawRoom]) =>
            Object.entries(map(map(rawRoom).inputs)).map(([role, binding]) => ({
              role: `rooms.${room}.${role}`,
              binding,
              path: ['rooms', room, 'inputs', role],
            }))
          ),
        ];
        const hasQualification = Object.keys(qualification).length > 0;
        return (
          <fieldset key={systemKey} className='configuration-group'>
            <legend>{text(system.friendly_name) || systemKey}</legend>
            <InputField
              label='Profil ogrzewania'
              value={system.profile ?? 'Diagnostic'}
              onChange={value => update([...path, 'profile'], value)}
            />
            <p>
              Stan zapisanego profilu — {readinessLabels[savedSystem?.status ?? 'unknown']}.{' '}
              {dirty ? 'Zmiany robocze wymagają zapisu i walidacji.' : 'Stan bieżącego nadzoru jest widoczny na stronie Ogrzewanie.'}
            </p>
            {savedSystem && savedSystem.rules.length > 0 && (
              <details>
                <summary>Kontrole zapisanego profilu</summary>
                <ul>
                  {savedSystem.rules.map(rule => (
                    <li key={rule.key}>
                      {rule.key} — {readinessLabels[rule.status]}
                      {rule.requiredRoles.length > 0 && <small> · {rule.requiredRoles.join(', ')}</small>}
                    </li>
                  ))}
                </ul>
              </details>
            )}
            {bindings.map(item => (
              <BindingFields
                key={item.role}
                label={savedSystem?.bindings[item.role] ? `${item.role} · ${readinessLabels[savedSystem.bindings[item.role]]}` : item.role}
                binding={map(item.binding)}
                update={(suffix, value) => update([...path, ...item.path, ...suffix], value)}
              />
            ))}
            {!hasQualification && (
              <button
                type='button'
                className='text-link'
                onClick={() =>
                  update([...path, 'qualification'], {
                    schema_version: 1,
                    equipment_ref: '',
                    reviewed_at: '',
                    policy_fingerprint: '',
                    bindings: {},
                  })
                }
              >
                Dodaj dowody kwalifikacji
              </button>
            )}
            {hasQualification && (
              <details open>
                <summary>Dowody kwalifikacji</summary>
                <p>Podaj odwołania do dokumentacji urządzenia i źródeł. Datę przeglądu zapisz w UTC, np. 2026-01-30T12:00:00Z.</p>
                <div className='configuration-grid'>
                  <InputField
                    label='Referencja urządzenia'
                    value={qualification.equipment_ref}
                    onChange={value => update([...path, 'qualification', 'equipment_ref'], value)}
                  />
                  <InputField
                    label='Data przeglądu (UTC)'
                    value={qualification.reviewed_at}
                    onChange={value => update([...path, 'qualification', 'reviewed_at'], value)}
                  />
                  <InputField
                    label='Odcisk sprawdzonego profilu'
                    value={qualification.policy_fingerprint}
                    onChange={value => update([...path, 'qualification', 'policy_fingerprint'], value)}
                  />
                  {savedFingerprint && (
                    <button
                      type='button'
                      className='text-link'
                      onClick={() => update([...path, 'qualification', 'policy_fingerprint'], savedFingerprint)}
                    >
                      Wstaw odcisk zapisanego profilu
                    </button>
                  )}
                </div>
                {savedFingerprint && text(qualification.policy_fingerprint) && qualification.policy_fingerprint !== savedFingerprint && (
                  <p role='status'>Odcisk dowodu nie odpowiada zapisanemu profilowi urządzenia.</p>
                )}
                {bindings
                  .filter(item => map(item.binding).freshness === 'source_timestamp')
                  .map(item => {
                    const evidence = map(map(qualification.bindings)[item.role]);
                    const base = [...path, 'qualification', 'bindings', item.role];
                    return (
                      <details key={item.role}>
                        <summary>Dowód źródła — {item.role}</summary>
                        <div className='configuration-grid'>
                          <InputField
                            label='Dokument źródła'
                            value={evidence.producer_ref}
                            onChange={value => update([...base, 'producer_ref'], value)}
                          />
                          <InputField
                            label='Znaczenie sygnału'
                            value={evidence.meaning}
                            onChange={value => update([...base, 'meaning'], value)}
                          />
                          <InputField
                            label='Uzasadnienie niezależności'
                            value={evidence.independence_basis}
                            onChange={value => update([...base, 'independence_basis'], value)}
                          />
                          <InputField
                            label='Obieg i powiązania'
                            value={evidence.topology_basis}
                            onChange={value => update([...base, 'topology_basis'], value || undefined)}
                          />
                          <label className='configuration-field'>
                            <span>Górna granica odstępu próbek (s)</span>
                            <input
                              type='number'
                              min={0.001}
                              step='any'
                              value={typeof evidence.cadence_bound_seconds === 'number' ? evidence.cadence_bound_seconds : ''}
                              onChange={event =>
                                update(
                                  [...base, 'cadence_bound_seconds'],
                                  event.target.value === '' ? undefined : event.target.valueAsNumber
                                )
                              }
                            />
                          </label>
                        </div>
                      </details>
                    );
                  })}
                <button type='button' className='text-link' onClick={() => update([...path, 'qualification'], undefined)}>
                  Usuń wpis kwalifikacji
                </button>
              </details>
            )}
          </fieldset>
        );
      })}
    </>
  );
}
