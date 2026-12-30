import { expect, test } from '@playwright/test';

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
