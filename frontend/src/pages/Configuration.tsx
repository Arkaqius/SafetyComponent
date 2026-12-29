import { useCallback, useEffect, useMemo, useRef, useState, type ReactNode } from 'react';
import { useConfig, useHass } from '@hakit/core';
import { Link, useLocation } from 'react-router-dom';
import ConfigurationObjectEditor from '../components/ConfigurationObjectEditor';
import ProviderParameterEditor from '../components/ProviderParameterEditor';
import BatteryDiscovery from '../components/BatteryDiscovery';
import EntityInput from '../components/EntityInput';
import HeatingConfigurationFields from '../components/HeatingConfigurationFields';
import HelpTooltip from '../components/HelpTooltip';
import { ConfigurationEntityContext } from '../components/configurationEntityContext';
import { configurationEntityOptions } from '../domain/configurationEntities';
import type { EntityMap } from '../domain/safety';
import {
  externalTimingFields,
  normalizeMonitorConfiguration,
  registrySchemas,
  validateExternalTimingDraft,
} from '../components/configurationFieldSchemas';
import { effectiveFunctionalSafetySettings, functionalSafetySettings } from '../domain/functionalSafetySettings';
import {
  importUserConfiguration,
  loadUserConfiguration,
  saveUserConfiguration,
  prepareConfigurationRestart,
  type ConfigurationMap,
  ConfigurationApiError,
} from '../userConfigurationApi';
import {
  decodeProviderCatalogue,
  categoryRows,
  readProviderParameters,
  setCategoryProvider,
  setProviderParameter,
  validateProviderDraft,
  type ProviderFieldError,
} from '../domain/providerConfiguration';
import { canRestartConfiguration, configurationRestartMessage } from '../domain/configurationRestart';
import type { SavedHeatingQualification } from '../domain/heatingQualification';

const DEFAULT_NOTIFICATION_URL = '/local_safety_component_dev';

const configurationPages = {
  general: [['general', 'Ogólne']],
  installation: [
    ['rooms', 'Pomieszczenia'],
    ['openings', 'Drzwi i okna'],
    ['detectors', 'Detektory'],
  ],
  components: [
    ['external-hazards', 'Zagrożenia zewnętrzne'],
    ['temperature', 'Temperatura'],
    ['doors', 'Drzwi i bramy'],
    ['entity-monitor', 'Monitoring encji'],
    ['indoor-hazards', 'Zagrożenia wewnętrzne'],
    ['heating', 'Monitoring ogrzewania'],
    ['system-health', 'Zdrowie systemu'],
    ['safety_routines', 'Scenariusze bezpieczeństwa'],
  ],
} as const;

const configurationTabs = [
  ['general', 'Ogólne'],
  ['installation', 'Instalacja HA'],
  ['components', 'Ustawienia komponentów'],
] as const;

type ConfigurationTab = keyof typeof configurationPages;

function configurationPath(tab: ConfigurationTab, page: string = configurationPages[tab][0][0]) {
  return tab === 'general' ? '/configuration/general' : `/configuration/${tab}/${page}`;
}

function resolveConfigurationPage(pathname: string): { tab: ConfigurationTab; page: string } {
  const [, , section, subsection] = pathname.split('/');
  if (section === 'installation' || section === 'components') {
    const pages = configurationPages[section];
    return { tab: section, page: pages.find(([key]) => key === subsection)?.[0] ?? pages[0][0] };
  }
  if (configurationPages.installation.some(([key]) => key === section)) return { tab: 'installation', page: section };
  if (section === 'health') return { tab: 'components', page: 'system-health' };
  if (section === 'settings') return { tab: 'components', page: 'external-hazards' };
  if (section === 'safety_routines') return { tab: 'components', page: 'safety_routines' };
  return { tab: 'general', page: 'general' };
}

function newConfiguration(source: ConfigurationMap) {
  const draft = normalizeMonitorConfiguration(source);
  return updatePath(draft, ['notification', 'mobile', 'default_url'], DEFAULT_NOTIFICATION_URL);
}

const registrySections = [
  {
    key: 'safety_routines',
    title: 'Scenariusze bezpieczeństwa',
    description: 'Kontrole na żądanie, oczekiwane stany i automatyczne wyzwalacze. Nowe scenariusze są domyślnie wyłączone.',
  },
  { key: 'rooms', title: 'Pomieszczenia', description: 'Czujniki temperatury, obszary i przypisane otwory.' },
  { key: 'openings', title: 'Drzwi, bramy i okna', description: 'Fizyczne otwory oraz ich role bezpieczeństwa.' },
  { key: 'detectors', title: 'Detektory zagrożeń', description: 'Czujniki dymu, gazu, tlenku węgla i zalania.' },
] as const;

type SaveState = 'idle' | 'saving' | 'saved';

export default function Configuration() {
  const { tab, page } = resolveConfigurationPage(useLocation().pathname);
  const [template, setTemplate] = useState<ConfigurationMap | null>(null);
  const haConfig = useConfig();
  const connection = useHass(store => store.connection);
  const rawEntities = useHass(store => store.entities);
  const entityOptions = useMemo(() => configurationEntityOptions(rawEntities as unknown as EntityMap), [rawEntities]);
  const [restarting, setRestarting] = useState(false);
  const [restartMessage, setRestartMessage] = useState('');
  const [draft, setDraft] = useState<ConfigurationMap | null>(null);
  const [systemDefaults, setSystemDefaults] = useState<ConfigurationMap>({});
  const [savedHeatingQualification, setSavedHeatingQualification] = useState<SavedHeatingQualification>();
  const [revision, setRevision] = useState('');
  const [setupRequired, setSetupRequired] = useState(false);
  const [validationError, setValidationError] = useState<string | null>(null);
  const [saveState, setSaveState] = useState<SaveState>('idle');
  const [error, setError] = useState<string | null>(null);
  const [dirty, setDirty] = useState(false);
  const [fieldErrors, setFieldErrors] = useState<ProviderFieldError[]>([]);
  const providerCatalogue = useMemo(() => decodeProviderCatalogue(asMap(systemDefaults.external_hazard)), [systemDefaults]);
  const fileInputRef = useRef<HTMLInputElement>(null);

  const load = useCallback(async () => {
    setError(null);
    try {
      const document = await loadUserConfiguration();
      setDraft(
        document.setup_required && !document.validation_error
          ? newConfiguration(document.user_config)
          : normalizeMonitorConfiguration(document.user_config)
      );
      setTemplate(document.template_user_config ? newConfiguration(document.template_user_config) : null);
      setSystemDefaults(document.system_defaults ?? {});
      setSavedHeatingQualification(document.heating_qualification);
      setRevision(document.revision);
      setSetupRequired(document.setup_required);
      setValidationError(document.validation_error ?? null);
      setDirty(false);
      setSaveState('idle');
      setFieldErrors([]);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Nie udało się pobrać konfiguracji');
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const update = useCallback(
    (path: string[], value: unknown) => {
      if (restarting) return;
      setDraft(current => (current ? updatePath(current, path, value) : current));
      setDirty(true);
      setSaveState('idle');
      setFieldErrors([]);
    },
    [restarting]
  );

  const save = async () => {
    if (!draft || restarting) return;
    const timingErrors = validateExternalTimingDraft(draft);
    if (timingErrors.length) {
      setFieldErrors(timingErrors);
      setError(timingErrors.map(item => item.message).join(' '));
      return;
    }
    const country = stringValue(asMap(asMap(draft.installation).site).country_code)
      .trim()
      .toUpperCase();
    const providerErrors = validateProviderDraft(providerCatalogue, draft, country);
    if (providerErrors.length || (providerCatalogue.error && asMap(draft.components_enabled).ExternalHazardComponent === true)) {
      setFieldErrors(providerErrors);
      setError('Sprawdź parametry źródeł danych.');
      return;
    }
    setSaveState('saving');
    setError(null);
    try {
      const document = await saveUserConfiguration(draft, revision);
      setDraft(normalizeMonitorConfiguration(document.user_config));
      setSavedHeatingQualification(document.heating_qualification);
      setRevision(document.revision);
      setSetupRequired(false);
      setValidationError(null);
      setDirty(false);
      setSaveState('saved');
      setFieldErrors([]);
    } catch (caught) {
      setSaveState('idle');
      setError(caught instanceof Error ? caught.message : 'Nie udało się zapisać konfiguracji');
      setFieldErrors(caught instanceof ConfigurationApiError ? caught.fieldErrors : []);
    }
  };

  const resetDraft = () => {
    if (
      !template ||
      restarting ||
      !window.confirm(
        'Przywrócić formularz do publicznego szablonu? Usuniesz z formularza wszystkie własne powiązania i nadpisania. Prywatny plik nie zmieni się, dopóki nie klikniesz „Zapisz”. Możesz anulować reset przez „Odrzuć zmiany”.'
      )
    )
      return;
    setDraft(structuredClone(template));
    setDirty(true);
    setSaveState('idle');
    setValidationError(null);
  };

  const restartApp = async () => {
    if (!connection || !canRestartConfiguration(dirty, setupRequired, Boolean(validationError), saveState === 'saving' || restarting))
      return;
    if (
      !window.confirm(
        'Uruchomić ponownie aplikację SafetyComponent i zastosować zapisane zmiany? Monitoring bezpieczeństwa oraz ten panel będą chwilowo niedostępne. Restart nie kasuje konfiguracji ani historii i nie restartuje całego Home Assistant.'
      )
    )
      return;
    setRestarting(true);
    setRestartMessage('Sprawdzanie zapisanego configu przed restartem…');
    try {
      const appSlug = await prepareConfigurationRestart(revision);
      const services = await connection.sendMessagePromise<Record<string, Record<string, unknown>>>({ type: 'get_services' });
      setRestartMessage('Wysyłanie żądania restartu. Panel może chwilowo utracić połączenie.');
      await connection.sendMessagePromise<unknown>(configurationRestartMessage(appSlug, services));
      setRestartMessage(
        'HA przyjął żądanie restartu. Odśwież panel i sprawdź logi oraz stan SafetyComponent — przyjęcie żądania nie potwierdza poprawnego uruchomienia backendu.'
      );
    } catch (caught) {
      setRestartMessage(
        'Restart nie został potwierdzony. Jeśli panel utracił połączenie, odśwież go i sprawdź stan aplikacji przed ponowną próbą.'
      );
      setError(caught instanceof Error ? caught.message : 'Nie udało się zlecić restartu.');
      setRestarting(false);
    }
  };

  const importFile = async (file: File) => {
    if (restarting) return;
    if (!/\.ya?ml$/i.test(file.name)) {
      setError('Wybierz plik .yml lub .yaml');
      return;
    }
    if (file.size > 400 * 1024) {
      setError('Plik YAML jest zbyt duży (limit 400 KiB)');
      return;
    }
    setError(null);
    try {
      const imported = await importUserConfiguration(await file.text());
      setDraft(normalizeMonitorConfiguration(imported));
      setDirty(true);
      setSaveState('idle');
      setValidationError(null);
    } catch (caught) {
      setError(caught instanceof Error ? caught.message : 'Nie udało się wczytać pliku');
    }
  };

  if (!draft) {
    return (
      <div className='page-stack'>
        <section className='panel configuration-loading'>
          <strong>{error ? 'Konfiguracja jest niedostępna' : 'Wczytywanie konfiguracji…'}</strong>
          {error ? <p>{error}</p> : null}
          {error ? (
            <button className='primary-button' onClick={() => void load()} type='button'>
              Spróbuj ponownie
            </button>
          ) : null}
        </section>
      </div>
    );
  }

  const components = asMap(draft.components_enabled);
  const componentToggle = (name: string) => (
    <ToggleField
      checked={Boolean(components[name])}
      label='Włącz komponent'
      onChange={value => update(['components_enabled', name], value)}
    />
  );
  const localization = asMap(draft.localization);
  const notification = asMap(draft.notification);
  const mobile = asMap(notification.mobile);
  const localNotification = asMap(notification.local);
  const installation = asMap(draft.installation);
  const site = asMap(installation.site);
  const commonEntities = asMap(installation.common_entities);
  const defaults = asMap(installation.component_settings);
  const temperatureDefaults = asMap(defaults.temperature);
  const safetyDoorDefaults = asMap(defaults.safety_door);
  const entityMonitorDefaults = asMap(defaults.entity_monitor);
  const externalHazardDefaults = asMap(defaults.external_hazard);
  const weatherSettings = asMap(externalHazardDefaults.weather);
  const airQualitySettings = asMap(externalHazardDefaults.outdoor_air_quality);
  const componentOverrides = asMap(entityMonitorDefaults.component_overrides);
  const temperatureSystem = asMap(systemDefaults.temperature);
  const safetyDoorSystem = asMap(systemDefaults.safety_door);
  const entityMonitorSystem = asMap(systemDefaults.entity_monitor);
  const externalHazardSystem = asMap(systemDefaults.external_hazard);
  const country = stringValue(site.country_code).trim().toUpperCase();
  const providerChoices = categoryRows(providerCatalogue, draft, country);
  const changeProviderDraft = (next: ConfigurationMap) => {
    if (restarting) return;
    setDraft(next);
    setDirty(true);
    setSaveState('idle');
    setFieldErrors([]);
    setError(null);
  };
  const weatherSystem = asMap(externalHazardSystem.weather);
  const airQualitySystem = asMap(externalHazardSystem.outdoor_air_quality);
  const detectorProfiles = stringList(systemDefaults.detector_profiles);
  const functionalSafety = asMap(installation.functional_safety);
  const batteryMonitoring = asMap(functionalSafety.battery_monitoring);
  const hostMemory = asMap(functionalSafety.host_memory);
  const backup = asMap(functionalSafety.backup);
  const periodicTests = asMap(functionalSafety.periodic_tests);
  const updates = asMap(functionalSafety.updates);
  const functionalSafetyPackaged = asMap(systemDefaults.functional_safety);
  const functionalSafetyOverrides = asMap(defaults.functional_safety);
  const functionalSafetySystem = effectiveFunctionalSafetySettings(functionalSafetyPackaged, functionalSafetyOverrides);
  const detectorSchema = detectorProfiles.length
    ? {
        ...registrySchemas.detectors,
        profile: {
          ...registrySchemas.detectors.profile,
          kind: 'select' as const,
          options: detectorProfiles.map(profile => [profile, profile] as [string, string]),
          initial: detectorProfiles[0],
        },
      }
    : registrySchemas.detectors;
  const timezones = supportedTimezones(stringValue(site.timezone));

  const pageContent = (
    <div className='page-stack configuration-page'>
      <section className='panel configuration-action-bar' aria-label='Akcje konfiguracji'>
        <div className='configuration-actions'>
          <input
            accept='.yml,.yaml'
            aria-label='Wybierz plik user_config YAML'
            className='sr-only'
            onChange={event => {
              const file = event.target.files?.[0];
              if (file) void importFile(file);
              event.target.value = '';
            }}
            ref={fileInputRef}
            type='file'
          />
          <button className='secondary-button' disabled={restarting} onClick={() => fileInputRef.current?.click()} type='button'>
            Wczytaj user_config YAML
          </button>
          <button
            className='secondary-button'
            disabled={restarting || !dirty || saveState === 'saving'}
            onClick={() => void load()}
            type='button'
          >
            Odrzuć zmiany
          </button>
          <button
            className='secondary-button'
            disabled={restarting || !template || saveState === 'saving'}
            onClick={resetDraft}
            type='button'
          >
            Resetuj formularz do szablonu
          </button>
          <button
            className='primary-button'
            disabled={restarting || !dirty || saveState === 'saving'}
            onClick={() => void save()}
            type='button'
          >
            {saveState === 'saving' ? 'Zapisywanie…' : setupRequired ? 'Utwórz user_config.yml' : 'Zapisz konfigurację'}
          </button>
          <button
            className='secondary-button'
            disabled={
              !connection || !canRestartConfiguration(dirty, setupRequired, Boolean(validationError), saveState === 'saving' || restarting)
            }
            onClick={() => void restartApp()}
            title='Najpierw zapisz lub odrzuć zmiany. Restart dotyczy tylko aplikacji SafetyComponent.'
            type='button'
          >
            {restarting ? 'Restart aplikacji…' : 'Uruchom ponownie aplikację'}
          </button>
        </div>
      </section>

      <div className='configuration-navigation'>
        <div className='configuration-navigation-header'>
          <h2 className='label-with-help'>
            Ustawienia SafetyComponent
            <HelpTooltip
              label='Zapis i zastosowanie konfiguracji'
              text='Zapis obejmuje wszystkie podstrony. Uruchom ponownie aplikację, aby zastosować zapisane ustawienia.'
            />
          </h2>
          <a
            className='configuration-help-link'
            href='https://github.com/Arkaqius/SafetyComponent/blob/main/frontend/CONFIGURATION.md'
            rel='noopener noreferrer'
            target='_blank'
          >
            Pomoc: opis pól konfiguracji
          </a>
        </div>
        <nav className='configuration-subpages' aria-label='Kategorie konfiguracji'>
          {configurationTabs.map(([key, label]) => (
            <Link aria-current={tab === key ? 'true' : undefined} className='secondary-button' key={key} to={configurationPath(key)}>
              {label}
            </Link>
          ))}
        </nav>
        {tab !== 'general' && (
          <nav className='configuration-subpages configuration-subpages-secondary' aria-label='Podstrony konfiguracji'>
            {configurationPages[tab].map(([key, label]) => (
              <Link
                aria-current={page === key ? 'page' : undefined}
                className='secondary-button'
                key={key}
                to={configurationPath(tab, key)}
              >
                {label}
              </Link>
            ))}
          </nav>
        )}
      </div>

      {setupRequired ? (
        <div className='configuration-message configuration-message-warning'>
          Pierwsza konfiguracja: wypełnij dane instalacji albo wczytaj istniejący plik YAML. SafetyFunctions pozostaje wyłączony do czasu
          zapisania poprawnego pliku i restartu aplikacji.
        </div>
      ) : null}
      {validationError ? (
        <div className='configuration-message configuration-message-error'>
          Zapisany plik wymaga poprawy: {validationError}. Możesz poprawić pola lub wczytać poprawny plik YAML.
        </div>
      ) : null}
      {dirty && !setupRequired ? (
        <div className='configuration-message configuration-message-warning'>
          Masz niezapisane zmiany. Sprawdź wartości i kliknij „Zapisz konfigurację”, aby zastąpić bieżący plik.
        </div>
      ) : null}
      {error ? <div className='configuration-message configuration-message-error'>{error}</div> : null}
      {restartMessage && (
        <div className='configuration-message configuration-message-warning' role='status'>
          {restartMessage}
        </div>
      )}
      {saveState === 'saved' ? (
        <div className='configuration-message configuration-message-success'>
          Konfiguracja została zapisana i zweryfikowana. Uruchom ponownie aplikację SafetyComponent, aby zastosować zmiany.
        </div>
      ) : null}

      <section className='panel configuration-section' hidden={page !== 'general'}>
        <SectionHeader title='Ogólne' description='Ustawienia aplikacji i dane wspólne dla instalacji.' />
        <ConfigurationGroup title='Instalacja Home Assistant'>
          <p className='configuration-ha-location'>
            Współrzędne HA: {haConfig ? `${haConfig.latitude}, ${haConfig.longitude}` : 'oczekiwanie na Home Assistant'}
          </p>
          <div className='configuration-grid'>
            <SelectField
              label='Strefa czasowa'
              help='Strefa używana do interpretacji lokalnych alertów; współrzędne pochodzą z HA.'
              value={stringValue(site.timezone)}
              onChange={value => update(['installation', 'site', 'timezone'], value)}
              options={timezones.map(zone => [zone, zone])}
            />
            <TextField
              label='Kod kraju'
              help='Dwuliterowy kod kraju dla reguł administracyjnych, np. PL.'
              value={stringValue(site.country_code)}
              onChange={value => update(['installation', 'site', 'country_code'], value.toUpperCase())}
            />
            <TextField
              label='Encja temperatury zewnętrznej'
              entityDomains={['sensor']}
              help='Encja używana przez komponent temperatury, jeśli jest włączony.'
              value={stringValue(commonEntities.outside_temp)}
              onChange={value => update(['installation', 'common_entities', 'outside_temp'], value)}
            />
          </div>
        </ConfigurationGroup>
        <ConfigurationGroup title='Język'>
          <div className='configuration-grid'>
            <SelectField
              label='Język'
              help='Język komunikatów i nazw publikowanych przez SafetyComponent.'
              value={stringValue(localization.language, 'pl')}
              onChange={value => update(['localization', 'language'], value)}
              options={[
                ['pl', 'Polski'],
                ['en', 'English'],
                ['de', 'Deutsch'],
              ]}
            />
          </div>
        </ConfigurationGroup>
        <ConfigurationGroup title='Powiadomienia'>
          <div className='configuration-grid'>
            <TextField
              label='Domyślny adres po kliknięciu powiadomienia'
              help='Ścieżka w Home Assistant otwierana po dotknięciu powiadomienia.'
              defaultValue='/'
              value={stringValue(mobile.default_url)}
              onChange={value => update(['notification', 'mobile', 'default_url'], value)}
            />
            <TextAreaField
              label='Usługi powiadomień (jedna w wierszu)'
              help='Wpisz usługi notify/<nazwa>, dostępne w tej instalacji.'
              value={stringList(mobile.services).join('\n')}
              onChange={value => update(['notification', 'mobile', 'services'], splitLines(value))}
            />
            <TextField
              label='Lokalna encja światła (opcjonalnie)'
              entityDomains={['light']}
              value={stringValue(localNotification.light_entity)}
              onChange={value => update(['notification', 'local', 'light_entity'], value || undefined)}
            />
            <TextField
              label='Lokalna encja alarmu (opcjonalnie)'
              entityDomains={[]}
              value={stringValue(localNotification.alarm_entity)}
              onChange={value => update(['notification', 'local', 'alarm_entity'], value || undefined)}
            />
          </div>
        </ConfigurationGroup>
      </section>

      <section className='panel configuration-section' hidden={page !== 'external-hazards'}>
        <SectionHeader
          title='Zagrożenia zewnętrzne'
          description='Wybierz źródła pogody i jakości powietrza oraz dostosuj progi i czasy oceny.'
        />
        {componentToggle('ExternalHazardComponent')}
        <ConfigurationGroup title='Źródła danych zewnętrznych'>
          <div className='provider-configuration'>
            <p>
              Wybierz źródło dla każdego rodzaju danych albo je wyłącz. Parametry dotyczą wybranego pluginu. Zapis wymaga osobnego restartu,
              aby zmienić działające monitorowanie.
            </p>
            {providerCatalogue.error ? (
              <p className='configuration-message configuration-message-error' role='alert'>
                {providerCatalogue.error}
              </p>
            ) : null}
            {providerChoices.map(row => {
              const plugin = row.plugin;
              const values = plugin ? readProviderParameters(draft, plugin) : null;
              const categoryErrors = fieldErrors.filter(error => error.path[1] === 'external_sources' && error.path[2] === row.capability);
              return (
                <details
                  className='configuration-group'
                  key={row.capability}
                  data-capability={row.capability}
                  data-provider-id={plugin?.id}
                >
                  <summary>{row.label}</summary>
                  <div className='configuration-group-body'>
                    <label className='configuration-field'>
                      <span>Źródło: {row.label}</span>
                      <select
                        aria-label={`Źródło: ${row.label}`}
                        disabled={restarting}
                        value={row.selected === undefined ? '__unselected__' : (row.selected ?? '')}
                        onChange={event => changeProviderDraft(setCategoryProvider(draft, row.capability, event.target.value || null))}
                      >
                        {row.selected === undefined ? (
                          <option value='__unselected__' disabled>
                            Wybierz źródło lub wyłącz
                          </option>
                        ) : null}
                        <option value=''>Wyłączone</option>
                        {typeof row.selected === 'string' && !row.options.some(option => option.id === row.selected) ? (
                          <option value={row.selected}>{plugin?.displayName ?? row.selected} — nieprawidłowy wybór</option>
                        ) : null}
                        {row.options.map(option => (
                          <option value={option.id} key={option.id}>
                            {option.displayName}
                          </option>
                        ))}
                      </select>
                    </label>
                    {row.error ? (
                      <p className='configuration-message configuration-message-error' role='alert'>
                        {row.error}
                      </p>
                    ) : null}
                    {categoryErrors.map((error, index) => (
                      <p key={index} className='configuration-message configuration-message-error' role='alert'>
                        {error.message}
                      </p>
                    ))}
                    {plugin && values ? (
                      <>
                        <p>{plugin.description}</p>
                        {plugin.dataKind === 'synthetic' ? (
                          <p className='configuration-message configuration-message-warning'>
                            Źródło testowe — dane syntetyczne. Nie zapewnia rzeczywistego monitorowania ani sterowania.
                          </p>
                        ) : null}
                        <small>
                          Zakres:{' '}
                          {plugin.hazards
                            .map(
                              hazard =>
                                ({
                                  frost: 'mróz',
                                  wind: 'wiatr',
                                  rain: 'deszcz',
                                  storm: 'burza',
                                  outdoor_air_pollution: 'zanieczyszczenie powietrza',
                                })[hazard] ?? hazard
                            )
                            .join(', ')}
                          .
                        </small>
                        <ProviderParameterEditor
                          plugin={plugin}
                          values={values}
                          active={!row.error && components.ExternalHazardComponent !== false}
                          disabled={restarting}
                          errors={fieldErrors}
                          onChange={(name, value) => changeProviderDraft(setProviderParameter(draft, plugin, name, value))}
                        />
                      </>
                    ) : null}
                  </div>
                </details>
              );
            })}
          </div>
        </ConfigurationGroup>
        <ConfigurationGroup title='Progi i czasy oceny'>
          <p className='configuration-field-help'>
            Pogoda jest potwierdzana domyślnie przez 75 s. Kwalifikacja otwartych drzwi i bram przez 60 s biegnie równolegle. Limit 120 s
            obejmuje cały przepływ do przyjęcia powiadomienia przez HA lub zgłoszenia błędu. Jakość powietrza ma osobne 300 s, a wycofanie
            alarmu wymaga oddzielnych 120 s wiarygodnego ustąpienia warunku.
          </p>
          <div className='configuration-grid'>
            {(
              [
                ['frost_watch_c', 'Obserwacja mrozu (°C)'],
                ['frost_warning_c', 'Ostrzeżenie przed mrozem (°C)'],
                ['gust_watch_m_s', 'Obserwacja porywów (m/s)'],
                ['gust_warning_m_s', 'Ostrzeżenie o porywach (m/s)'],
                ['precipitation_warning_mm_h', 'Ostrzeżenie o opadach (mm/h)'],
                ['persistence_seconds', externalTimingFields.weather.label],
              ] as const
            ).map(([key, label]) => (
              <NumberField
                key={key}
                label={label}
                optional
                defaultValue={String(weatherSystem[`default_${key}`] ?? '')}
                help={key === 'persistence_seconds' ? externalTimingFields.weather.help : 'Puste pole używa wartości systemowej.'}
                minimum={key === 'persistence_seconds' ? 1 : undefined}
                maximum={key === 'persistence_seconds' ? 75 : undefined}
                value={numberValue(weatherSettings[key])}
                onChange={value => update(['installation', 'component_settings', 'external_hazard', 'weather', key], value)}
              />
            ))}
            <NumberField
              label='Próg jakości powietrza (AQI)'
              optional
              defaultValue={String(airQualitySystem.default_warning_at ?? '')}
              help='Puste pole używa wartości systemowej.'
              value={numberValue(airQualitySettings.warning_at)}
              onChange={value =>
                update(['installation', 'component_settings', 'external_hazard', 'outdoor_air_quality', 'warning_at'], value)
              }
            />
            <NumberField
              label={externalTimingFields.outdoor_air_quality.label}
              optional
              minimum={1}
              defaultValue={String(airQualitySystem.default_persistence_seconds ?? 300)}
              help={externalTimingFields.outdoor_air_quality.help}
              value={numberValue(airQualitySettings.persistence_seconds)}
              onChange={value =>
                update(['installation', 'component_settings', 'external_hazard', 'outdoor_air_quality', 'persistence_seconds'], value)
              }
            />
          </div>
        </ConfigurationGroup>
      </section>

      <section className='panel configuration-section' hidden={page !== 'temperature'}>
        <SectionHeader
          title='Temperatura'
          description='Ustaw domyślne progi dla pomieszczeń. Wartości przypisane do pomieszczenia mają pierwszeństwo.'
        />
        {componentToggle('TemperatureComponent')}
        <ConfigurationGroup title='Progi temperatury'>
          <div className='configuration-grid'>
            <NumberField
              label='Minimalna temperatura (°C)'
              optional
              defaultValue={String(temperatureSystem.default_low_temperature_c ?? '')}
              help='Próg dla wszystkich pomieszczeń bez własnego progu.'
              value={numberValue(temperatureDefaults.low_temperature_c)}
              onChange={value => update(['installation', 'component_settings', 'temperature', 'low_temperature_c'], value)}
            />
            <NumberField
              label='Maksymalna temperatura (°C)'
              optional
              defaultValue={String(temperatureSystem.default_high_temperature_c ?? '')}
              help='Próg dla wszystkich pomieszczeń bez własnego progu.'
              value={numberValue(temperatureDefaults.high_temperature_c)}
              onChange={value => update(['installation', 'component_settings', 'temperature', 'high_temperature_c'], value)}
            />
          </div>
        </ConfigurationGroup>
      </section>

      <section className='panel configuration-section' hidden={page !== 'doors'}>
        <SectionHeader title='Drzwi i bramy' description='Ustaw domyślny czas, po którym aplikacja zgłosi otwarte drzwi lub bramę.' />
        {componentToggle('SafetyDoorsComponent')}
        <ConfigurationGroup title='Czas otwarcia'>
          <NumberField
            label='Timeout drzwi i bram (s)'
            optional
            defaultValue={String(safetyDoorSystem.default_timeout_seconds ?? '')}
            help='Czas, po którym otwarty otwór zgłasza stan alarmowy.'
            value={numberValue(safetyDoorDefaults.timeout_seconds)}
            onChange={value => update(['installation', 'component_settings', 'safety_door', 'timeout_seconds'], value)}
          />
        </ConfigurationGroup>
      </section>

      <section className='panel configuration-section' hidden={page !== 'entity-monitor'}>
        <SectionHeader title='Monitoring encji' description='Ustaw czas rozruchu, dodatkowe encje i wyjątki monitoringu.' />
        {componentToggle('EntityMonitorComponent')}
        <ConfigurationGroup title='Rozruch i monitorowane encje'>
          <div className='configuration-grid'>
            <NumberField
              label='Czas ochronny po starcie (s)'
              optional
              defaultValue={String(entityMonitorSystem.default_startup_grace_seconds ?? '')}
              help='Domyślnie 10 minut na rozruch diagnostyki. Wykrywanie zagrożeń działa od razu.'
              value={numberValue(entityMonitorDefaults.startup_grace_seconds)}
              onChange={value => update(['installation', 'component_settings', 'entity_monitor', 'startup_grace_seconds'], value)}
            />
            <p className='configuration-field-help'>
              Częstotliwość kontroli jest dobierana automatycznie do maksymalnego wieku raportu i czasu potwierdzenia awarii.
            </p>
          </div>
          <ConfigurationObjectEditor
            description='Wyjątki dla zależności należących do komponentów. Monitorowane encje dodatkowe są poniżej.'
            label='Wyjątki monitoringu encji'
            value={componentOverrides}
            schema={registrySchemas.component_overrides}
            onChange={value => update(['installation', 'component_settings', 'entity_monitor', 'component_overrides'], value)}
          />
          <ConfigurationObjectEditor
            label='Dodatkowe monitorowane encje'
            description='Encje używane przez logikę innych komponentów są monitorowane automatycznie. Dodawaj tu tylko pozostałe.'
            value={asMap(installation.monitored_entities)}
            schema={registrySchemas.monitored_entities}
            onChange={value => update(['installation', 'monitored_entities'], value)}
          />
        </ConfigurationGroup>
      </section>

      <section className='panel configuration-section' hidden={page !== 'indoor-hazards'}>
        <SectionHeader title='Zagrożenia wewnętrzne' description='Monitorowanie detektorów dymu, gazu, tlenku węgla i zalania.' />
        {componentToggle('InternalEnvironmentalHazardMonitorComponent')}
        <Link to='/configuration/installation/detectors'>Skonfiguruj detektory</Link>
      </section>

      <section className='panel configuration-section' hidden={page !== 'heating'}>
        <SectionHeader title='Monitoring ogrzewania' description='Włącz monitorowanie ogrzewania dla tej instalacji.' />
        {componentToggle('HeatingSystemMonitorComponent')}
        {page === 'heating' && (
          <HeatingConfigurationFields
            systems={asMap(installation.heating_systems)}
            saved={savedHeatingQualification}
            dirty={dirty}
            update={(path, value) => update(['installation', 'heating_systems', ...path], value)}
          />
        )}
      </section>

      <section className='panel configuration-section' hidden={page !== 'system-health'}>
        <SectionHeader
          title='Zdrowie systemu i konserwacja'
          description='Skonfiguruj encje diagnostyczne hosta, stan łączności i przypomnienia o konserwacji.'
        />
        <ConfigurationGroup title='Łączność WAN'>
          <div className='configuration-grid'>
            <TextField
              label='Encja łączności WAN (opcjonalnie)'
              entityDomains={[]}
              help='Wspólna dla powiadomień i diagnostyki WAN. Stany on/online/connected oznaczają połączenie; off/offline/disconnected — brak. Sam stan nie dowodzi, że każdy serwis w Internecie działa.'
              value={stringValue(notification.wan_entity)}
              onChange={value => update(['notification', 'wan_entity'], value || null)}
            />
          </div>
        </ConfigurationGroup>
        <ConfigurationGroup title='Pamięć hosta'>
          <div className='configuration-grid'>
            <TextField
              label='Pamięć dostępna hosta'
              entityDomains={['sensor']}
              help='Encja sensor.* podająca dostępną pamięć tego samego hosta co Home Assistant; wymagana razem z PSI.'
              value={stringValue(hostMemory.available_entity)}
              onChange={value => update(['installation', 'functional_safety', 'host_memory', 'available_entity'], value)}
            />
            <TextField
              label='Presja pamięci hosta (PSI, %)'
              entityDomains={['sensor']}
              help='Encja sensor.* memory PSI some, np. średnia 60 s. Obie encje muszą dotyczyć tego samego hosta.'
              value={stringValue(hostMemory.psi_entity)}
              onChange={value => update(['installation', 'functional_safety', 'host_memory', 'psi_entity'], value)}
            />
          </div>
          <p>
            Progi instalacji: pamięć dostępna ≤ {String(functionalSafetySystem.memory_low_available_mib ?? '—')} MiB i PSI ≥{' '}
            {String(functionalSafetySystem.memory_high_psi_percent ?? '—')}% przez{' '}
            {String(functionalSafetySystem.memory_qualification_seconds ?? '—')} s. Po zmianie konfiguracji uruchom aplikację ponownie.
          </p>
          {functionalSafety.host_memory ? (
            <button
              className='secondary-button'
              onClick={() => update(['installation', 'functional_safety', 'host_memory'], null)}
              type='button'
            >
              Usuń obie encje pamięci
            </button>
          ) : null}
        </ConfigurationGroup>
        <ConfigurationGroup title='Obciążenie procesora'>
          <div className='configuration-grid'>
            <TextField
              label='Obciążenie CPU hosta (%)'
              entityDomains={['sensor']}
              help='Opcjonalna encja sensor.* procesora hosta Home Assistant. Czas potwierdzenia można nadpisać w sekcji Progi i harmonogramy.'
              value={stringValue(functionalSafety.host_cpu_entity)}
              onChange={value => update(['installation', 'functional_safety', 'host_cpu_entity'], value || null)}
            />
          </div>
          <p>
            Próg CPU instalacji: ≥ {String(functionalSafetySystem.cpu_high_percent ?? '—')}% przez{' '}
            {String(functionalSafetySystem.cpu_qualification_seconds ?? '—')} s (L3).
          </p>
        </ConfigurationGroup>
        <ConfigurationGroup title='Dysk hosta'>
          <div className='configuration-grid'>
            <TextField
              label='Wolne miejsce na dysku hosta'
              entityDomains={['sensor']}
              help='Opcjonalna encja sensor.* dla dysku Home Assistant, w MiB, GiB lub bajtach. Nie podawaj procentu zajętości.'
              value={stringValue(functionalSafety.host_disk_free_entity)}
              onChange={value => update(['installation', 'functional_safety', 'host_disk_free_entity'], value || null)}
            />
          </div>
          <p>
            Próg alarmu ≤ {String(functionalSafetySystem.disk_low_free_mib ?? 1024)} MiB, powrót ≥{' '}
            {String(functionalSafetySystem.disk_recovery_free_mib ?? 2048)} MiB.
          </p>
        </ConfigurationGroup>
        <ConfigurationGroup title='Temperatura hosta'>
          <div className='configuration-grid'>
            <TextField
              label='Temperatura hosta (°C)'
              entityDomains={['sensor']}
              help='Opcjonalna encja sensor.* temperatury procesora lub hosta Home Assistant; nie temperatura pomieszczenia.'
              value={stringValue(functionalSafety.host_temperature_entity)}
              onChange={value => update(['installation', 'functional_safety', 'host_temperature_entity'], value || null)}
            />
          </div>
          <p>
            Próg alarmu ≥ {String(functionalSafetySystem.host_temperature_high_c ?? 80)}°C, powrót ≤{' '}
            {String(functionalSafetySystem.host_temperature_recovery_c ?? 70)}°C.
          </p>
        </ConfigurationGroup>
        <ConfigurationGroup title='Kopie zapasowe'>
          <div className='configuration-grid'>
            <TextField
              label='Ostatnia udana kopia zapasowa'
              entityDomains={['sensor']}
              help='Encja sensor.* z datą i czasem ostatniej udanej kopii (nie ostatniej próby). Wypełnienie włącza monitoring backupu.'
              value={stringValue(backup.last_success_entity)}
              onChange={value =>
                update(['installation', 'functional_safety', 'backup'], value ? { ...backup, last_success_entity: value } : null)
              }
            />
            <TextField
              label='Błąd kopii zapasowej (opcjonalnie)'
              entityDomains={['binary_sensor']}
              help='Encja binary_sensor.*: on oznacza błąd. Najpierw podaj encję ostatniej udanej kopii.'
              value={stringValue(backup.failure_entity)}
              disabled={!backup.last_success_entity}
              onChange={value => update(['installation', 'functional_safety', 'backup', 'failure_entity'], value || null)}
            />
          </div>
          <p>Maksymalny wiek kopii wynosi {String(functionalSafetySystem.backup_max_age_hours ?? 48)} h.</p>
          {functionalSafety.backup ? (
            <button
              className='secondary-button'
              type='button'
              onClick={() => update(['installation', 'functional_safety', 'backup'], null)}
            >
              Wyłącz monitoring kopii zapasowych
            </button>
          ) : null}
        </ConfigurationGroup>
        <ConfigurationGroup title='Testy okresowe'>
          <ToggleField
            label='Przypominaj o sprawdzeniu dostarczenia powiadomień'
            checked={periodicTests.notification_delivery !== false}
            onChange={value => update(['installation', 'functional_safety', 'periodic_tests', 'notification_delivery'], value)}
          />
          <ToggleField
            label='Przypominaj o odtworzeniu backupu na osobnym systemie testowym'
            checked={periodicTests.backup_restore === true}
            onChange={value => update(['installation', 'functional_safety', 'periodic_tests', 'backup_restore'], value)}
          />
          <p>
            Interwały instalacji: powiadomienia {String(functionalSafetySystem.notification_test_interval_days ?? 30)} dni, odtworzenie
            kopii {String(functionalSafetySystem.backup_restore_test_interval_days ?? 180)} dni. Wynik rzeczywiście wykonanego testu
            zapiszesz w widoku Zdrowie funkcji. Te ustawienia nie wysyłają wiadomości, nie uruchamiają syren i nie odtwarzają backupu.
          </p>
        </ConfigurationGroup>
        <ConfigurationGroup title='Aktualizacje'>
          <div className='configuration-grid'>
            {(
              [
                ['home_assistant_core', 'Home Assistant Core'],
                ['home_assistant_os', 'Home Assistant OS'],
                ['home_assistant_supervisor', 'Home Assistant Supervisor'],
                ['safety_component', 'SafetyComponent App'],
              ] as const
            ).map(([key, label]) => (
              <TextField
                key={key}
                label={`Encja aktualizacji: ${label}`}
                entityDomains={['update']}
                help='Opcjonalna encja update.*; dostępna aktualizacja ma poziom ostrzeżenia L3.'
                value={stringValue(updates[key])}
                onChange={value => update(['installation', 'functional_safety', 'updates', key], value || null)}
              />
            ))}
          </div>
        </ConfigurationGroup>
        <BatteryDiscovery
          enabled={batteryMonitoring.enabled !== false}
          excluded={stringList(batteryMonitoring.excluded_devices)}
          staleAfterSeconds={Number(functionalSafetySystem.battery_stale_after_seconds ?? 86400)}
          onEnabledChange={value => update(['installation', 'functional_safety', 'battery_monitoring', 'enabled'], value)}
          onExcludedChange={value => update(['installation', 'functional_safety', 'battery_monitoring', 'excluded_devices'], value)}
        />
        <ConfigurationGroup title='Ręczne źródła baterii'>
          <ConfigurationObjectEditor
            label='Ręczne źródła baterii'
            description='Jedno urządzenie w jednym wpisie; możesz podać czujnik procentowy, binarny lub oba. Urządzenia wyłączone pomiń albo ustaw Monitoruj urządzenie na nie.'
            value={asMap(functionalSafety.remote_batteries)}
            onChange={value => update(['installation', 'functional_safety', 'remote_batteries'], value)}
            schema={registrySchemas.remote_batteries}
          />
        </ConfigurationGroup>
        <ConfigurationGroup title='Progi i harmonogramy'>
          <p>
            Wpisana wartość zastępuje systemowy default. Wyczyść pole, aby do niego wrócić. Progi powrotu muszą zachowywać margines: pamięć
            i dysk powyżej progu alarmu; PSI, CPU i temperatura poniżej. Zmiany wymagają zapisu i restartu. Interwały testów przeliczają
            termin od ostatniego wyniku — nie oznaczają wykonania nowego testu.
          </p>
          {functionalSafetySettings.map(([title, fields]) => (
            <ConfigurationGroup key={title} title={title}>
              <div className='configuration-grid'>
                {fields.map(([key, label]) => (
                  <NumberField
                    key={key}
                    label={label}
                    optional
                    defaultValue={String(functionalSafetyPackaged[key] ?? '')}
                    help='Puste pole używa wartości systemowej. Poziom alarmu i kontrola jakości źródła pozostają bez zmian.'
                    value={numberValue(functionalSafetyOverrides[key])}
                    onChange={value => update(['installation', 'component_settings', 'functional_safety', key], value)}
                  />
                ))}
              </div>
            </ConfigurationGroup>
          ))}
          <button
            className='secondary-button'
            type='button'
            onClick={() => update(['installation', 'component_settings', 'functional_safety'], {})}
          >
            Przywróć domyślne ustawienia Functional Safety
          </button>
        </ConfigurationGroup>
      </section>

      {registrySections.map(section => (
        <section className='panel configuration-section' hidden={page !== section.key} key={section.key}>
          <SectionHeader title={section.title} description={section.description} />
          <ConfigurationObjectEditor
            label={section.title}
            description='Nazwy kluczy są stabilnymi identyfikatorami. Zapis zostanie sprawdzony względem modelu konfiguracji.'
            value={asMap(installation[section.key])}
            schema={section.key === 'detectors' ? detectorSchema : registrySchemas[section.key]}
            onChange={value => update(['installation', section.key], value)}
          />
        </section>
      ))}
    </div>
  );
  return <ConfigurationEntityContext.Provider value={entityOptions}>{pageContent}</ConfigurationEntityContext.Provider>;
}

function ConfigurationGroup({ title, children }: { title: string; children: ReactNode }) {
  return (
    <details className='configuration-group'>
      <summary>{title}</summary>
      <div className='configuration-group-body'>{children}</div>
    </details>
  );
}

function SectionHeader({ title, description }: { title: string; description: string }) {
  return (
    <div className='panel-header configuration-section-header'>
      <div>
        <h2>{title}</h2>
        <p>{description}</p>
      </div>
    </div>
  );
}

function ToggleField({ label, checked, onChange }: { label: string; checked: boolean; onChange: (value: boolean) => void }) {
  return (
    <label className='configuration-toggle'>
      <input checked={checked} onChange={event => onChange(event.target.checked)} type='checkbox' />
      <span>{label}</span>
    </label>
  );
}

function TextField({
  label,
  value,
  onChange,
  help,
  defaultValue,
  disabled = false,
  entityDomains,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  help?: string;
  defaultValue?: string;
  disabled?: boolean;
  entityDomains?: string[];
}) {
  return (
    <label className='configuration-field'>
      <span title={help}>{label}</span>
      {entityDomains ? (
        <EntityInput label={label} value={value} onChange={onChange} domains={entityDomains} disabled={disabled} />
      ) : (
        <input disabled={disabled} onChange={event => onChange(event.target.value)} value={value} />
      )}
      <FieldHelp help={help} defaultValue={defaultValue} />
    </label>
  );
}

function NumberField({
  label,
  value,
  optional = false,
  help,
  defaultValue,
  minimum,
  maximum,
  onChange,
}: {
  label: string;
  value: number | undefined;
  optional?: boolean;
  help?: string;
  defaultValue?: string;
  minimum?: number;
  maximum?: number;
  onChange: (value: number | undefined) => void;
}) {
  const [text, setText] = useState(value === undefined ? '' : String(value));

  useEffect(() => {
    setText(value === undefined ? '' : String(value));
  }, [value]);

  return (
    <label className='configuration-field'>
      <span title={help}>{label}</span>
      <input
        aria-label={label}
        inputMode='decimal'
        onBlur={() => {
          if (text === '' && optional) onChange(undefined);
          else if (!Number.isFinite(Number(text))) setText(value === undefined ? '' : String(value));
        }}
        onChange={event => {
          const next = event.target.value;
          setText(next);
          if (next === '' && optional) onChange(undefined);
          else if (Number.isFinite(Number(next))) onChange(Number(next));
        }}
        type='number'
        min={minimum}
        max={maximum}
        step='any'
        value={text}
      />
      <FieldHelp help={help} defaultValue={defaultValue} />
    </label>
  );
}

function TextAreaField({
  label,
  value,
  onChange,
  help,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  help?: string;
}) {
  return (
    <label className='configuration-field'>
      <span title={help}>{label}</span>
      <textarea onChange={event => onChange(event.target.value)} rows={4} value={value} />
      <FieldHelp help={help} />
    </label>
  );
}

function SelectField({
  label,
  value,
  options,
  onChange,
  help,
}: {
  label: string;
  value: string;
  options: Array<[string, string]>;
  onChange: (value: string) => void;
  help?: string;
}) {
  return (
    <label className='configuration-field'>
      <span title={help}>{label}</span>
      <select onChange={event => onChange(event.target.value)} value={value}>
        {options.map(([optionValue, optionLabel]) => (
          <option key={optionValue} value={optionValue}>
            {optionLabel}
          </option>
        ))}
      </select>
      <FieldHelp help={help} />
    </label>
  );
}

function FieldHelp({ help, defaultValue }: { help?: string; defaultValue?: string }) {
  if (!help && !defaultValue) return null;
  return (
    <small className='configuration-field-help'>
      {help}
      {defaultValue ? `${help ? ' ' : ''}Domyślnie: ${defaultValue}.` : ''}
    </small>
  );
}

function asMap(value: unknown): ConfigurationMap {
  return value && typeof value === 'object' && !Array.isArray(value) ? (value as ConfigurationMap) : {};
}

function stringValue(value: unknown, fallback = ''): string {
  return typeof value === 'string' ? value : fallback;
}

function numberValue(value: unknown): number | undefined {
  return typeof value === 'number' && Number.isFinite(value) ? value : undefined;
}

function stringList(value: unknown): string[] {
  return Array.isArray(value) ? value.filter((item): item is string => typeof item === 'string') : [];
}

function splitLines(value: string): string[] {
  return value
    .split('\n')
    .map(item => item.trim())
    .filter(Boolean);
}

function updatePath(source: ConfigurationMap, path: string[], value: unknown): ConfigurationMap {
  const [head, ...tail] = path;
  if (!head) return source;
  const copy = { ...source };
  if (tail.length === 0) {
    if (value === undefined) delete copy[head];
    else copy[head] = value;
    return copy;
  }
  copy[head] = updatePath(asMap(copy[head]), tail, value);
  return copy;
}

function supportedTimezones(current: string): string[] {
  const intl = Intl as typeof Intl & { supportedValuesOf?: (key: string) => string[] };
  const zones = intl.supportedValuesOf?.('timeZone') ?? ['Europe/Warsaw', 'Europe/London', 'UTC'];
  return Array.from(new Set([current, ...zones].filter(Boolean))).sort();
}
