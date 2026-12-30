import { expect, test } from '@playwright/test';
import type { UserConfigurationDocument } from '../../src/userConfigurationApi';

test('heating source editing keeps the draft after a rejected revision', async ({ page }) => {
  await page.route('**/*', route => (new URL(route.request().url()).hostname === '127.0.0.1' ? route.continue() : route.abort()));
  await page.goto('/#/configuration/components/heating');
  await page.waitForFunction(() => Boolean(window.__safetyHomeConfigurationMock));
  const seedSource = await page.evaluate(() => window.__safetyHomeConfigurationMock!.snapshot());
  const installation = seedSource.user_config.installation as Record<string, unknown>;
  installation.heating_systems = {
    Main: {
      friendly_name: 'Kotłownia',
      profile: 'Diagnostic',
      inputs: {
        flow_temperature: {
          entity_id: 'sensor.fixture_flow',
          evidence_kind: 'measurement',
          independence_group: 'fixture',
          freshness: 'availability_only',
        },
      },
    },
  };
  await page.addInitScript((seed: UserConfigurationDocument) => {
    const saved = sessionStorage.getItem('saved-heating-configuration-fixture');
    if (saved) {
      window.__safetyHomeConfigurationSeed = JSON.parse(saved);
      return;
    }
    window.__safetyHomeConfigurationSeed = {
      ...seed,
      revision: 'heating-fixture',
      setup_required: false,
      heating_qualification: {
        schema_version: 1,
        source: 'saved',
        systems: {
          Main: {
            profile: 'Diagnostic',
            status: 'diagnostic_only',
            policy_fingerprint: 'a'.repeat(64),
            bindings: { flow_temperature: 'diagnostic_only' },
          },
        },
      },
    };
  }, seedSource);
  await page.reload();
  const heating = page.getByRole('group', { name: 'Kotłownia' });
  await expect(heating).toBeVisible();
  const flow = heating.locator('summary').filter({ hasText: /^flow_temperature(?: · |$)/ });
  await flow.focus();
  await page.keyboard.press('Enter');
  await heating.getByLabel('Źródło czasu obserwacji').selectOption('source_timestamp');
  const attribute = heating.getByLabel('Atrybut czasu próbki');
  await expect(attribute).toBeVisible();
  await attribute.fill('sample_at');
  await heating.getByLabel('Maksymalny wiek próbki (s)').fill('10');
  await expect(heating.getByText('Tylko diagnostyka', { exact: false }).first()).toBeVisible();
  await heating.getByRole('button', { name: 'Dodaj dowody kwalifikacji' }).click();
  await heating.getByLabel('Referencja urządzenia').fill('Dokument fikcyjnego kotła');
  await heating.getByLabel('Data przeglądu (UTC)').fill('2026-01-30T12:00:00Z');
  await heating.getByRole('button', { name: 'Wstaw odcisk zapisanego profilu' }).click();
  await heating.getByText('Dowód źródła — flow_temperature', { exact: true }).click();
  await heating.getByLabel('Dokument źródła').fill('Kontrakt fikcyjnego źródła');
  await heating.getByLabel('Znaczenie sygnału').fill('Temperatura czynnika');
  await heating.getByLabel('Uzasadnienie niezależności').fill('Niezależny pomiar');
  await heating.getByLabel('Górna granica odstępu próbek (s)').fill('5');

  await page.evaluate(() =>
    window.__safetyHomeConfigurationMock!.failNext({
      error: 'revision_conflict',
      message: 'Konfiguracja zmieniła się w innej sesji.',
      status: 409,
    })
  );
  const save = page.getByRole('button', { name: 'Zapisz konfigurację' });
  await save.click();
  await expect(page.getByText('Konfiguracja zmieniła się w innej sesji.', { exact: true })).toBeVisible();
  await expect(attribute).toHaveValue('sample_at');
  await save.click();
  await expect(page.getByText('Konfiguracja została zapisana i zweryfikowana.', { exact: false })).toBeVisible();
  await page.evaluate(() => {
    const saved = window.__safetyHomeConfigurationMock!.snapshot();
    sessionStorage.setItem('saved-heating-configuration-fixture', JSON.stringify(saved));
  });
  await page.reload();
  await expect(heating).toBeVisible();
  await flow.click();
  await expect(heating.getByLabel('Źródło czasu obserwacji')).toHaveValue('source_timestamp');
  await expect(attribute).toHaveValue('sample_at');
  await expect(heating.getByLabel('Maksymalny wiek próbki (s)')).toHaveValue('10');
  await expect(heating.getByLabel('Referencja urządzenia')).toHaveValue('Dokument fikcyjnego kotła');
  await heating.getByText('Dowód źródła — flow_temperature', { exact: true }).click();
  await expect(heating.getByLabel('Znaczenie sygnału')).toHaveValue('Temperatura czynnika');
  expect(await page.evaluate(() => document.documentElement.scrollWidth)).toBeLessThanOrEqual(page.viewportSize()!.width);
});
