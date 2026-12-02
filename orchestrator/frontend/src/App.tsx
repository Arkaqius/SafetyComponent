const messages = {
  pl: { title: 'Orkiestrator przepływów pracy' },
  en: { title: 'Workflow orchestrator' },
  de: { title: 'Workflow-Orchestrator' },
} as const;

// Bootstrap shell only; workflow actions belong to subsequent UI tasks.
// @relation(F005-SW-014, scope=range_start, role=Implementation)
// @relation(F005-SW-026, scope=range_start, role=Implementation)
export default function App({ locale = 'pl' }: { locale?: keyof typeof messages }) {
  return (
    <main lang={locale}>
      <h1>{messages[locale].title}</h1>
    </main>
  );
}
// @relation(F005-SW-026, scope=range_end, role=Implementation)
// @relation(F005-SW-014, scope=range_end, role=Implementation)

// In-source bootstrap smoke: removed from production by the Vite define.
// Later workflow fixtures live in tests/ and are collected by the same runner.
if (import.meta.vitest) {
  const { expect, it } = import.meta.vitest;

  it('renders the Polish application shell by default', async () => {
    const { renderToStaticMarkup } = await import('react-dom/server');
    expect(renderToStaticMarkup(<App />)).toBe(
      '<main lang="pl"><h1>Orkiestrator przepływów pracy</h1></main>',
    );
  });

  it.each(['pl', 'en', 'de'] as const)(
    'renders the %s shell with equal message coverage',
    async (locale) => {
      const { renderToStaticMarkup } = await import('react-dom/server');
      expect(Object.keys(messages[locale])).toEqual(Object.keys(messages.pl));
      expect(renderToStaticMarkup(<App locale={locale} />)).toContain(
        `<main lang="${locale}"><h1>${messages[locale].title}</h1></main>`,
      );
    },
  );
}
