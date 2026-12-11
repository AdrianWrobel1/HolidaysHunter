import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { ThemeToggle } from '@/components/app/ThemeToggle';
import { TelegramSetting } from '@/components/settings/TelegramSetting';

export const metadata: Metadata = { title: 'Ustawienia' };

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-[13px] font-semibold uppercase tracking-wide text-muted-foreground">{title}</h2>
      {children}
    </section>
  );
}

export default function SettingsPage() {
  return (
    <PageShell title="Ustawienia">
      <div className="flex flex-col gap-6">
        <Section title="Wygląd">
          <ThemeToggle />
        </Section>
        <Section title="Powiadomienia">
          <div className="overflow-hidden rounded-2xl border border-border bg-card">
            <TelegramSetting />
          </div>
          <p className="text-xs text-muted-foreground">
            Które wyszukiwania wysyłają powiadomienia, ustawisz dzwonkiem w Obserwowanych.
          </p>
        </Section>
        <Section title="Co sprawdzamy">
          <p className="rounded-2xl border border-dashed border-input bg-card p-4 text-sm text-muted-foreground">
            Kraje, lotniska i częstotliwość importu pojawią się tutaj, gdy serwer udostępni je do zmiany. Na razie ustawia się
            je w konfiguracji backendu.
          </p>
        </Section>
      </div>
    </PageShell>
  );
}
