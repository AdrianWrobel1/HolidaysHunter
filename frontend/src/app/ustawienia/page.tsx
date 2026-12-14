import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { ThemeToggle } from '@/components/app/ThemeToggle';
import { DisplaySettings, SearchDefaults } from '@/components/settings/LocalSettings';
import { SettingsSection } from '@/components/settings/parts';
import { MyDealsSetting } from '@/components/settings/MyDealsSetting';
import { PhoneAccess } from '@/components/settings/PhoneAccess';
import { AlertSettingsForm, DataStatus, ImportSettingsForm, StorageStatus, TripCostSettingsForm } from '@/components/settings/ServerSettings';
import { TelegramSetting } from '@/components/settings/TelegramSetting';
import { DiySettingsForm, WeeklyReportSetting } from '@/components/trips/TripSettings';

export const metadata: Metadata = { title: 'Ustawienia' };

const SECTIONS = [
  { id: 'okazje', label: 'Moje okazje' },
  { id: 'wyglad', label: 'Wygląd' },
  { id: 'wyszukiwanie', label: 'Wyszukiwanie' },
  { id: 'powiadomienia', label: 'Powiadomienia' },
  { id: 'import', label: 'Co sprawdzamy' },
  { id: 'dane', label: 'Dane' },
  { id: 'miejsce', label: 'Miejsce na dane' },
  { id: 'koszty', label: 'Koszty wyjazdu' },
  { id: 'lot-hotel', label: 'Lot + hotel' },
  { id: 'telefon', label: 'Telefon' },
];

export default function SettingsPage() {
  return (
    <PageShell title="Ustawienia" width="narrow">
      <div className="lg:grid lg:grid-cols-[180px_minmax(0,1fr)] lg:gap-10">
        <nav aria-label="Sekcje ustawień" className="sticky top-8 hidden self-start lg:block">
          <ul className="flex flex-col gap-0.5 text-sm">
            {SECTIONS.map((s) => (
              <li key={s.id}>
                <a href={`#${s.id}`} className="block rounded-lg px-3 py-2 text-muted-foreground hover:bg-secondary hover:text-foreground">
                  {s.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>

        <div className="flex flex-col gap-8">
          <SettingsSection id="okazje" title="Moje okazje" description="Odpowiedzi z kreatora. Decydują, co pokazuje zakładka „Okazje”.">
            <MyDealsSetting />
          </SettingsSection>

          <SettingsSection id="wyglad" title="Wygląd">
            <ThemeToggle />
            <DisplaySettings />
          </SettingsSection>

          <SettingsSection id="wyszukiwanie" title="Wyszukiwanie" description="Zapamiętane w tej przeglądarce.">
            <SearchDefaults />
          </SettingsSection>

          <SettingsSection id="powiadomienia" title="Powiadomienia" description="Które wyszukiwania wysyłają powiadomienia, ustawisz w Obserwowanych.">
            <div className="overflow-hidden rounded-2xl border border-border bg-card">
              <TelegramSetting />
            </div>
            <AlertSettingsForm />
            <WeeklyReportSetting />
          </SettingsSection>

          <SettingsSection id="import" title="Co sprawdzamy" description="Kraje, lotniska i częstotliwość automatycznego importu z biur.">
            <ImportSettingsForm />
          </SettingsSection>

          <SettingsSection id="dane" title="Dane">
            <DataStatus />
          </SettingsSection>

          <SettingsSection id="miejsce" title="Miejsce na dane" description="Co zajmuje bazę i jak się sama porządkuje.">
            <StorageStatus />
          </SettingsSection>

          <SettingsSection id="koszty" title="Koszty wyjazdu" description="Założenia do „prawdziwego kosztu wyjazdu” na stronie oferty i w porównaniu.">
            <TripCostSettingsForm />
          </SettingsSection>

          <SettingsSection id="lot-hotel" title="Lot + hotel kontra pakiet" description="Założenia do porównania na stronie oferty i w „Jadę gdziekolwiek”.">
            <DiySettingsForm />
          </SettingsSection>

          <SettingsSection id="telefon" title="Telefon">
            <PhoneAccess />
          </SettingsSection>
        </div>
      </div>
    </PageShell>
  );
}
