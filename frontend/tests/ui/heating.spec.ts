import { expect, test } from '@playwright/test';

test('diagnostic coverage puts the working check first and explains the excluded checks', async ({ page }, testInfo) => {
  await page.route('**/*', route => (new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort()));
  await page.goto('/#/heating');
  await page.waitForFunction(() => Boolean(window.__safetyHomeMock));
  await page.evaluate(() => {
    window.__safetyHomeMock.update({
      ready: true,
      connectionStatus: 'connected',
      entities: {
        'sensor.safety_coverage_state': { state: 'PARTIAL', attributes: { runtime_id: 'boiler-fixture' } },
        'sensor.heating_system_main': {
          state: 'healthy',
          attributes: {
            schema_version: 2,
            runtime_id: 'boiler-fixture',
            friendly_name: 'Kotłownia',
            phase_label: 'Nieznana faza pracy',
            state_label: 'Źródła dostępne',
            coverage: 'partial',
            coverage_label: 'Częściowe pokrycie',
            coverage_paths: { supervision: 'observed', response: 'excluded', delivery: 'evidence_missing' },
            inputs: [
              {
                label: 'Temperatura zasilania',
                source_name: 'Kocioł — zasilanie',
                value_label: '35 °C',
                value: 35,
                quality_label: 'Wiek pomiaru niepotwierdzony',
              },
              {
                label: 'Temperatura powrotu',
                source_name: 'Kocioł — powrót',
                value_label: '15 °C',
                value: 15,
                quality_label: 'Wiek pomiaru niepotwierdzony',
              },
              { label: 'Moc kotła', source_name: 'Moduł kotła', value_label: '35 %', value: 35 },
            ],
            rules: [
              {
                label: 'Nadzór źródeł',
                status: 'PASS',
                active: false,
                admission: 'diagnostic_only',
                contributors: [{ symptom_id: 'scale-fixture', measured_c: 70, target_c: 75, reference_target_c: 10, elapsed_seconds: 35 }],
              },
              { label: 'Odpowiedź kotła', status: 'DISABLED', active: false, admission: 'excluded' },
              { label: 'Dostarczanie ciepła', status: 'DISABLED', active: false, admission: 'evidence_missing' },
            ],
          },
        },
      },
    });
  });
  await expect(page.getByRole('heading', { name: 'Kotłownia' })).toBeVisible();
  await expect(page.getByRole('heading', { name: 'Nadzór źródeł' })).toBeVisible();
  await expect(page.getByText('Prawidłowo', { exact: true })).toBeVisible();
  await expect(page.getByText('Brak bieżących danych', { exact: true })).toHaveCount(0);
  await expect(page.getByText('Częściowe pokrycie')).toBeVisible();
  await expect(page.getByText('35 °C', { exact: true })).toBeVisible();
  await expect(page.getByText('15 °C', { exact: true })).toHaveAttribute('style', /color-mix/);
  await expect(page.getByText('35 °C', { exact: true })).toHaveAttribute('style', /color-mix/);
  await expect(page.getByText('35 %', { exact: true })).not.toHaveAttribute('style');
  await page.getByText('Pomiary i czas oceny').click();
  const color = (value: string) => page.getByText(value, { exact: true }).evaluate(element => getComputedStyle(element).color);
  expect(await color('70 °C')).toBe(await color('75 °C'));
  expect(await color('15 °C')).toBe(await color('10 °C'));
  expect(await color('35 °C')).not.toBe(await color('15 °C'));
  expect(await color('35 °C')).not.toBe(await color('70 °C'));
  expect(await color('15 °C')).not.toBe(await color('70 °C'));
  await page.getByText('Pomiary i czas oceny').click();
  const disclosure = page.getByText('Kontrole poza bieżącym nadzorem (2)');
  const excluded = page.locator('details').filter({ has: disclosure });
  await expect(excluded.getByText('Odpowiedź kotła', { exact: true })).toBeHidden();
  await page.screenshot({ path: testInfo.outputPath('heating-operator.png'), fullPage: true });

  await disclosure.focus();
  await page.keyboard.press('Enter');
  await expect(excluded.getByText('Wyłączona w wybranym profilu')).toBeVisible();
  await expect(excluded.getByText('Brakuje kwalifikacji źródeł')).toBeVisible();
  await expect(page.getByRole('link', { name: 'Otwórz konfigurację ogrzewania' })).toHaveAttribute(
    'href',
    '#/configuration/components/heating'
  );
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
});

test('a retained heating alarm opens only its notification attempts', async ({ page }) => {
  const incident = '00112233-4455-6677-8899-aabbccddeeff';
  await page.route('**/*', route => (new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort()));
  await page.goto('/#/heating');
  await page.waitForFunction(() => Boolean(window.__safetyHomeMock));
  await page.evaluate(id => {
    const snapshot = window.__safetyHomeMock.snapshot();
    const history = snapshot['sensor.notification_history'];
    const sample = (history.attributes.entries as Array<Record<string, unknown>>)[0];
    window.__safetyHomeMock.update({
      entities: {
        'sensor.safety_coverage_state': {
          state: 'UNKNOWN',
          attributes: { runtime_id: 'fixture', retained_heating_assertion_count: 2 },
        },
        'sensor.fault_heatingnoresponse': {
          state: 'UNEVALUABLE',
          attributes: {
            runtime_id: 'fixture',
            friendly_name: 'Brak odpowiedzi kotła',
            fault_id: 'HeatingNoResponse',
            active: true,
            level: 'level_3',
            category: 'H',
            retained_assertions: [{ fault_id: 'HeatingNoResponse', incident_id: id, installation: 'Removed' }],
          },
        },
        'sensor.notification_history': {
          ...history,
          attributes: {
            ...history.attributes,
            entries: [
              {
                ...sample,
                id: 'matching-heating-attempt',
                title: 'Próba dla tego alarmu',
                message: 'Próba dla tego alarmu',
                heating_incident_id: id,
              },
              {
                ...sample,
                id: 'unrelated-heating-attempt',
                title: 'Próba innego alarmu',
                message: 'Próba innego alarmu',
                heating_incident_id: '11223344-5566-7788-99aa-bbccddeeff00',
              },
            ],
          },
        },
      },
    });
  }, incident);
  await expect(page.getByRole('heading', { name: 'Brak skonfigurowanego monitoringu ogrzewania' })).toBeVisible();
  await expect(page.getByText('Pominięto szczegóły zachowanych alarmów (1).')).toBeVisible();

  const retained = page.getByRole('button', { name: 'Brak odpowiedzi kotła', exact: true });
  await retained.focus();
  await page.keyboard.press('Enter');
  const dialog = page.getByRole('dialog');
  await expect(dialog.getByRole('heading', { name: 'Historia powiadomień' })).toBeVisible();
  await expect(dialog.getByText('Próba dla tego alarmu', { exact: true }).first()).toBeVisible();
  await expect(dialog.getByText('Próba innego alarmu', { exact: true })).toHaveCount(0);
  await expect(dialog.getByText(/Wysłanie oznacza przyjęcie przez Home Assistant/)).toContainText(
    'Odbiór na telefonie nie jest potwierdzany.'
  );
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
  expect(await page.evaluate(() => window.__safetyHomeMock.messages.some(message => message.type === 'call_service'))).toBe(false);
});
