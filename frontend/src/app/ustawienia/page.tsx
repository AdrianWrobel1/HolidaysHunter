import type { Metadata } from 'next';

import { PageShell, UnderConstruction } from '@/components/app/PageShell';
import { ThemeToggle } from '@/components/app/ThemeToggle';

export const metadata: Metadata = { title: 'Ustawienia' };

export default function SettingsPage() {
  return (
    <PageShell title="Ustawienia">
      <section className="mb-6 flex flex-col gap-2">
        <h2 className="text-[13px] font-semibold uppercase tracking-wide text-muted-foreground">Wygląd</h2>
        <ThemeToggle />
      </section>
      <UnderConstruction what="Reszta ustawień (import, powiadomienia)" />
    </PageShell>
  );
}
