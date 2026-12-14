'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';
import { CalendarDays, CalendarHeart, GraduationCap, Wand2, X } from 'lucide-react';

import { SaveBar, SettingsSection } from '@/components/settings/parts';
import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { fetchFilterOptions } from '@/lib/api';
import { providerLabel } from '@/lib/format';
import { useBlacklist } from '@/lib/personal';
import { useUserPreferences } from '@/lib/value';
import type { Blacklist, UserPreferences } from '@/types/api';
import { SearchProfilesManager } from '@/components/profiles/SearchProfilesManager';
import { useSearchProfiles } from '@/lib/searchProfiles';
import { FlightEditor, PartyEditor, WeatherEditor } from './PrefEditors';

const FALLBACK_AIRPORTS = ['Warszawa', 'Katowice', 'Kraków', 'Gdańsk', 'Wrocław', 'Poznań', 'Łódź', 'Rzeszów', 'Lublin', 'Bydgoszcz', 'Szczecin', 'Warszawa-Modlin'];
const PROVIDERS = ['itaka', 'tui', 'rainbow', 'wakacje_pl', 'exim', 'grecos', 'anex'];


function Card({ children }: { children: React.ReactNode }) {
  return <div className="flex flex-col gap-4 rounded-2xl border border-border bg-card p-4">{children}</div>;
}

/** Profil: kim jesteś, jak podróżujesz i czego nie chcesz widzieć. Jeden zapis na serwerze. */
export function ProfileScreen() {
  const { prefs: saved, loaded, save } = useUserPreferences();
  const { current: who, profiles } = useSearchProfiles();
  const options = useQuery({ queryKey: ['filter-options'], queryFn: fetchFilterOptions, staleTime: 10 * 60_000 });
  // A draft belongs to the profile it was edited for: after switching to another person
  // it is dropped, so unsaved edits are never shown or saved under someone else's name.
  const [edit, setEdit] = useState<{ owner: string | undefined; prefs: UserPreferences } | null>(null);
  const draft = edit && edit.owner === who?.id ? edit.prefs : null;
  const setDraft = (prefs: UserPreferences | null) => setEdit(prefs ? { owner: who?.id, prefs } : null);
  const [savedAt, setSavedAt] = useState<number | null>(null);
  const p = draft ?? saved;
  const set = (patch: Partial<UserPreferences>) => setDraft({ ...p, ...patch });
  const airports = options.data?.departure_cities?.length ? options.data.departure_cities : FALLBACK_AIRPORTS;

  if (!loaded) return <div className="h-96 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />;

  const saveBar = (
    <div className="sticky bottom-20 z-20 rounded-2xl border border-border bg-card/95 p-2 shadow-sm backdrop-blur lg:bottom-4">
      <SaveBar
        dirty={draft !== null}
        saving={save.isPending}
        error={save.error?.message}
        savedAt={savedAt}
        onReset={() => setDraft(null)}
        onSave={() =>
          draft &&
          save.mutate(draft, {
            onSuccess: () => {
              setDraft(null);
              setSavedAt(Date.now());
            },
          })
        }
      />
    </div>
  );

  return (
    <div className="flex flex-col gap-8">
      {/* na telefonie tych ekranów nie ma w dolnym pasku */}
      <nav aria-label="Więcej narzędzi" className="flex flex-wrap gap-2 lg:hidden">
        <Link href="/urlop" className="inline-flex h-9 items-center gap-1.5 rounded-full border border-border bg-card px-3 text-sm font-medium">
          <CalendarHeart className="size-4 text-primary" aria-hidden="true" />
          Optymalizator urlopu
        </Link>
        <Link href="/kalendarz" className="inline-flex h-9 items-center gap-1.5 rounded-full border border-border bg-card px-3 text-sm font-medium">
          <CalendarDays className="size-4 text-primary" aria-hidden="true" />
          Kalendarz cen
        </Link>
      </nav>
      <SettingsSection
        id="dla-kogo"
        title="Dla kogo szukam"
        description="Szukasz też dla kogoś innego? Każdy profil ma własny skład i wiek dzieci, lotniska, budżet, pogodę, czarną listę, obserwowane hotele i alerty."
      >
        <SearchProfilesManager />
      </SettingsSection>

      <SettingsSection
        id="o-mnie"
        title={profiles.length > 1 && who ? `O mnie: ${who.name}` : 'O mnie'}
        description="Skład wpływa na ceny: biura liczą dziecko zależnie od wieku."
      >
        <Card>
          <label className="flex max-w-xs flex-col gap-1 text-xs text-muted-foreground">
            Jak się do Ciebie zwracać
            <Input value={p.display_name ?? ''} maxLength={60} placeholder="np. Adrian" onChange={(e) => set({ display_name: e.target.value || null })} />
          </label>
          <PartyEditor p={p} set={set} />
          <p className="text-xs text-muted-foreground">
            „Okazje” i alerty pokazują ceny dokładnie dla tego składu ({p.adults} dor.{p.children ? ` + ${p.children} dzieci` : ''}). ITAKA, Rainbow, TUI, Exim, Grecos i Anex
            liczą cenę pod wiek każdego dziecka; Wakacje.pl blokuje automatyczne pobieranie, więc stamtąd cen rodzinnych nie ma.
          </p>
        </Card>
      </SettingsSection>

      <SettingsSection id="budzet" title="Budżet">
        <Card>
          <div className="grid max-w-md grid-cols-2 gap-3">
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Maks. za osobę (zł)
              <Input type="number" min={0} step={100} value={p.budget_pp_max ?? ''} placeholder="bez limitu" onChange={(e) => set({ budget_pp_max: e.target.value ? Math.max(0, Number(e.target.value)) : null })} />
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Maks. za cały wyjazd (zł)
              <Input type="number" min={0} step={500} value={p.budget_total_max ?? ''} placeholder="bez limitu" onChange={(e) => set({ budget_total_max: e.target.value ? Math.max(0, Number(e.target.value)) : null })} />
            </label>
          </div>
          <p className="text-xs text-muted-foreground">Budżet całości to cena pakietu dla wszystkich osób razem. Oba limity działają w „Okazjach”.</p>
        </Card>
      </SettingsSection>

      <SettingsSection id="lotniska" title="Lotniska">
        <Card>
          <div className="flex flex-wrap gap-2">
            {airports.map((a) => (
              <Chip key={a} selected={p.home_airports.includes(a)} onClick={() => set({ home_airports: p.home_airports.includes(a) ? p.home_airports.filter((x) => x !== a) : [...p.home_airports, a] })}>
                {a}
              </Chip>
            ))}
          </div>
          <label className="flex items-center justify-between gap-3 text-sm">
            <span className="flex flex-col">
              Tylko wyloty z moich lotnisk, także w „Szukaj”
              <span className="text-xs text-muted-foreground">„Okazje” zawsze pokazują tylko Twoje lotniska.</span>
            </span>
            <Switch checked={p.airports_strict} onCheckedChange={(v) => set({ airports_strict: v })} />
          </label>
        </Card>
      </SettingsSection>

      <SettingsSection id="pogoda" title="Pogoda, jaką lubisz" description="Nie każdy chce 40°C. Oceniamy pogodę w ofercie i w porównaniu według tego.">
        <Card>
          <WeatherEditor w={p.weather} set={(weather) => set({ weather })} />
        </Card>
      </SettingsSection>

      <SettingsSection id="loty" title="Godziny lotów i czas wypoczynku">
        <Card>
          <FlightEditor f={p.flights} set={(flights) => set({ flights })} />
        </Card>
      </SettingsSection>

      {saveBar}

      <SettingsSection id="czarna-lista" title="Czarna lista" description="Tego nie pokażemy w Szukaj, Okazjach ani kalendarzu. Zapisuje się od razu.">
        <BlacklistEditor countries={options.data?.countries ?? []} />
      </SettingsSection>

      <SettingsSection id="samouczek" title="Samouczek i kreator">
        <Card>
          <p className="text-sm text-muted-foreground">Krótko, jak działa aplikacja, i pytania o to, czego szukasz. Możesz przejść je jeszcze raz.</p>
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="outline" size="sm">
              <Link href="/start">
                <Wand2 aria-hidden="true" />
                Kreator od nowa
              </Link>
            </Button>
            <Button asChild variant="outline" size="sm">
              <Link href="/start?samouczek=1">
                <GraduationCap aria-hidden="true" />
                Pokaż samouczek
              </Link>
            </Button>
          </div>
        </Card>
      </SettingsSection>
    </div>
  );
}

function Tag({ children, onRemove, disabled }: { children: React.ReactNode; onRemove: () => void; disabled?: boolean }) {
  return (
    <li className="inline-flex items-center gap-1 rounded-full bg-secondary py-1 pl-3 pr-1 text-sm">
      {children}
      <button type="button" onClick={onRemove} disabled={disabled} className="flex size-6 items-center justify-center rounded-full hover:bg-background" aria-label="Usuń z czarnej listy">
        <X className="size-3.5" aria-hidden="true" />
      </button>
    </li>
  );
}

function BlacklistEditor({ countries }: { countries: string[] }) {
  const { blacklist: bl, save, loaded } = useBlacklist();
  const [region, setRegion] = useState('');
  // jedna zmiana naraz: każdy zapis wysyła całą listę, więc równoległe kliknięcia by się nadpisały
  // ...i dopiero po wczytaniu zapisanej listy (inaczej pusta lista nadpisałaby zapisaną)
  const busy = save.isPending || !loaded;
  const put = (next: Partial<Blacklist>) => {
    if (!busy) save.mutate({ ...bl, ...next });
  };
  const total = bl.countries.length + bl.regions.length + bl.hotels.length + bl.providers.length + bl.offer_ids.length;

  return (
    <Card>
      <div className="flex flex-col gap-1.5">
        <span className="text-xs font-semibold text-muted-foreground">Kraje</span>
        <div className="flex flex-wrap gap-1.5">
          {countries.map((c) => (
            <Chip key={c} className="h-8 text-xs" disabled={busy} selected={bl.countries.includes(c)} onClick={() => put({ countries: bl.countries.includes(c) ? bl.countries.filter((x) => x !== c) : [...bl.countries, c] })}>
              {c}
            </Chip>
          ))}
          {!countries.length && <span className="text-sm text-muted-foreground">Brak krajów w bazie.</span>}
        </div>
      </div>
      <div className="flex flex-col gap-1.5">
        <span className="text-xs font-semibold text-muted-foreground">Biura</span>
        <div className="flex flex-wrap gap-1.5">
          {PROVIDERS.map((pr) => (
            <Chip key={pr} className="h-8 text-xs" disabled={busy} selected={bl.providers.includes(pr)} onClick={() => put({ providers: bl.providers.includes(pr) ? bl.providers.filter((x) => x !== pr) : [...bl.providers, pr] })}>
              {providerLabel(pr)}
            </Chip>
          ))}
        </div>
      </div>
      <form
        className="flex max-w-sm items-end gap-2"
        onSubmit={(e) => {
          e.preventDefault();
          if (region.trim()) put({ regions: [...bl.regions, region.trim()] });
          setRegion('');
        }}
      >
        <label className="flex flex-1 flex-col gap-1 text-xs text-muted-foreground">
          Region (np. Złote Piaski)
          <Input value={region} onChange={(e) => setRegion(e.target.value)} />
        </label>
        <Button type="submit" variant="outline" size="sm" disabled={!region.trim() || busy}>
          Dodaj
        </Button>
      </form>
      {(bl.regions.length > 0 || bl.hotels.length > 0 || bl.offer_ids.length > 0) && (
        <ul className="flex flex-wrap gap-1.5" aria-label="Ukryte regiony i hotele">
          {bl.regions.map((r) => (
            <Tag key={`r-${r}`} disabled={busy} onRemove={() => put({ regions: bl.regions.filter((x) => x !== r) })}>
              Region: {r}
            </Tag>
          ))}
          {bl.hotels.map((h) => (
            <Tag key={`h-${h.name}-${h.country}`} disabled={busy} onRemove={() => put({ hotels: bl.hotels.filter((x) => x !== h) })}>
              {h.name} ({h.country})
            </Tag>
          ))}
          {bl.offer_ids.length > 0 && (
            <Tag disabled={busy} onRemove={() => put({ offer_ids: [] })}>Pojedyncze oferty: {bl.offer_ids.length}</Tag>
          )}
        </ul>
      )}
      <p className="text-xs text-muted-foreground" aria-live="polite">
        {!loaded ? 'Wczytuję czarną listę…' : save.isPending ? 'Zapisuję…' : save.isError ? `Nie zapisano: ${save.error.message}` : total ? `Ukrywasz ${total} pozycji. Hotel ukryjesz też przyciskiem na karcie oferty.` : 'Nic nie ukrywasz. Hotel ukryjesz też przyciskiem na karcie oferty.'}
      </p>
    </Card>
  );
}
