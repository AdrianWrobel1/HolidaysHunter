'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Play, Plus, RefreshCw, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import {
  fetchAlertSettings,
  fetchImportOptions,
  fetchImportSettings,
  fetchSettingsStatus,
  fetchTripCostSettings,
  rescoreDeals,
  runImportNow,
  saveAlertSettings,
  saveImportSettings,
  saveTripCostSettings,
} from '@/lib/api';
import { formatAgo, providerLabel } from '@/lib/format';
import type { AlertSettings, ImportSettings, TripCostSettings } from '@/types/api';
import { NumberRow, Row, SaveBar, SettingsCard, SwitchRow } from './parts';
import { useServerSettings } from './useServerSettings';

const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);

function Loading() {
  return <div className="h-32 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />;
}

function LoadError({ what }: { what: string }) {
  return (
    <p role="alert" className="rounded-2xl border border-border bg-card p-4 text-sm text-muted-foreground">
      Nie udało się wczytać: {what}. Sprawdź, czy backend jest zaktualizowany i działa.
    </p>
  );
}

/** Co i jak często importujemy z biur podróży. */
export function ImportSettingsForm() {
  const s = useServerSettings<ImportSettings>('import', fetchImportSettings, saveImportSettings, [['settings-status']]);
  const options = useQuery({ queryKey: ['import-options'], queryFn: fetchImportOptions, staleTime: 10 * 60_000 });
  const [extra, setExtra] = useState('');
  if (s.query.isPending) return <Loading />;
  if (!s.value) return <LoadError what="ustawienia importu" />;
  const v = s.value;
  const countries = Array.from(new Set([...(options.data?.countries ?? []), ...v.countries])).sort((a, b) => a.localeCompare(b, 'pl'));
  const airports = Array.from(new Set([...(options.data?.departure_cities ?? []), ...v.departure_cities])).sort((a, b) => a.localeCompare(b, 'pl'));

  return (
    <div className="flex flex-col gap-2">
      <SettingsCard>
        <div className="flex flex-col gap-2 px-3.5 py-3">
          <span className="text-sm">Kraje ({v.countries.length})</span>
          <div className="flex flex-wrap gap-1.5">
            {countries.map((c) => (
              <Chip key={c} className="h-8 px-2.5 text-xs" selected={v.countries.includes(c)} onClick={() => s.set({ countries: toggle(v.countries, c) })}>
                {c}
              </Chip>
            ))}
          </div>
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              if (extra.trim()) s.set({ countries: [...v.countries, extra.trim()] });
              setExtra('');
            }}
          >
            <Input value={extra} onChange={(e) => setExtra(e.target.value)} placeholder="Inny kraj, np. Malta" className="h-9" />
            <Button type="submit" variant="outline" size="sm">
              <Plus aria-hidden="true" />
              Dodaj
            </Button>
          </form>
          <p className="text-xs text-muted-foreground">Każdy kraj to osobny import w każdym biurze, więc więcej krajów = dłuższy import.</p>
        </div>
        <div className="flex flex-col gap-2 px-3.5 py-3">
          <span className="text-sm">Lotniska wylotu {v.departure_cities.length === 0 && <span className="text-muted-foreground">(wszystkie)</span>}</span>
          <div className="flex flex-wrap gap-1.5">
            {airports.map((c) => (
              <Chip
                key={c}
                className="h-8 px-2.5 text-xs"
                selected={v.departure_cities.includes(c)}
                onClick={() => s.set({ departure_cities: toggle(v.departure_cities, c) })}
              >
                {c}
              </Chip>
            ))}
          </div>
          <p className="text-xs text-muted-foreground">Biura na razie nie zawsze filtrują po lotnisku przy imporcie; w wyszukiwarce filtr działa zawsze.</p>
        </div>
        <Row label="Jak często importować" hint="Dla każdego biura osobno">
          <select
            value={v.interval_minutes}
            onChange={(e) => s.set({ interval_minutes: Number(e.target.value) })}
            className="h-9 rounded-lg border border-input bg-card px-2 text-sm"
          >
            {[30, 60, 120, 180, 360, 720, 1440].map((m) => (
              <option key={m} value={m}>
                {m < 60 ? `co ${m} min` : m === 60 ? 'co godzinę' : m === 1440 ? 'raz na dobę' : `co ${m / 60} h`}
              </option>
            ))}
          </select>
        </Row>
        <SwitchRow
          id="profile-countries"
          label="Dodawaj kraje z zapisanych wyszukiwań"
          hint="Kraj z aktywnego wyszukiwania importuje się, nawet jeśli nie ma go wyżej"
          checked={v.include_profile_countries}
          onChange={(include_profile_countries) => s.set({ include_profile_countries })}
        />
        <SwitchRow
          id="paused"
          label="Wstrzymaj automatyczny import"
          hint="Np. gdy komputer ma być odciążony"
          checked={v.paused}
          onChange={(paused) => s.set({ paused })}
        />
      </SettingsCard>
      <SaveBar dirty={s.dirty} saving={s.saving} error={s.error} savedAt={s.savedAt} onSave={s.save} onReset={s.reset} />
    </div>
  );
}

/** Stan danych + "Importuj teraz" i "Przelicz okazje". */
export function DataStatus() {
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ['settings-status'], queryFn: fetchSettingsStatus, refetchInterval: 30_000 });
  const run = useMutation({ mutationFn: runImportNow, onSuccess: () => qc.invalidateQueries({ queryKey: ['settings-status'] }) });
  const rescore = useMutation({ mutationFn: rescoreDeals });
  if (status.isPending) return <Loading />;
  if (!status.data) return <LoadError what="stan danych" />;
  const d = status.data;
  const nextRuns = Object.values(d.scheduler.next_runs).filter(Boolean) as string[];
  const nextRun = nextRuns.sort()[0];

  return (
    <div className="flex flex-col gap-2">
      <SettingsCard>
        <div className="grid grid-cols-3 gap-2 px-3.5 py-3 text-center">
          {[
            { label: 'Dostępne oferty', value: d.offers_available },
            { label: 'Z oceną okazji', value: d.offers_scored },
            { label: 'Wszystkie w bazie', value: d.offers_total },
          ].map((x) => (
            <div key={x.label} className="rounded-xl bg-secondary px-2 py-2">
              <div className="tabular text-lg font-bold">{x.value.toLocaleString('pl-PL')}</div>
              <div className="text-[11px] text-muted-foreground">{x.label}</div>
            </div>
          ))}
        </div>
        {d.providers.map((p) => (
          <Row key={p.provider} label={providerLabel(p.provider)} hint={p.last_seen_at ? `ostatnio widziane ${formatAgo(p.last_seen_at)}` : 'brak danych'}>
            <span className="tabular text-sm font-semibold">{p.offers.toLocaleString('pl-PL')}</span>
          </Row>
        ))}
        <Row
          label="Import automatyczny"
          hint={
            !d.scheduler.enabled
              ? 'wyłączony w konfiguracji (SCHEDULER_ENABLED=false)'
              : d.scheduler.import_running
                ? 'trwa teraz…'
                : nextRun
                  ? `następny ${formatAgo(nextRun)}`
                  : 'czeka na start'
          }
        >
          <Button variant="outline" size="sm" onClick={() => run.mutate()} disabled={run.isPending || d.scheduler.import_running}>
            <Play aria-hidden="true" />
            Importuj teraz
          </Button>
        </Row>
        <Row label="Przelicz oceny okazji" hint={rescore.data ? `przeliczono ${rescore.data.rescored} ofert` : 'Po zmianie progów lub dużym imporcie'}>
          <Button variant="outline" size="sm" onClick={() => rescore.mutate()} disabled={rescore.isPending}>
            <RefreshCw className={rescore.isPending ? 'animate-spin' : undefined} aria-hidden="true" />
            Przelicz
          </Button>
        </Row>
      </SettingsCard>
      {run.data && <p className="px-1 text-xs text-muted-foreground">{run.data.message}</p>}
      {d.countries.length > 0 && (
        <p className="px-1 text-xs text-muted-foreground">
          Kraje w bazie: {d.countries.map((c) => `${c.country} (${c.offers})`).join(', ')}
        </p>
      )}
    </div>
  );
}

/** Progi powiadomień na Telegramie. */
export function AlertSettingsForm() {
  const s = useServerSettings<AlertSettings>('alerts', fetchAlertSettings, saveAlertSettings);
  if (s.query.isPending) return <Loading />;
  if (!s.value) return <LoadError what="progi powiadomień" />;
  const v = s.value;
  return (
    <div className="flex flex-col gap-2">
      <SettingsCard>
        <div className="px-3.5 pt-3 text-xs font-semibold text-muted-foreground">Obserwowana oferta: powiadom, gdy potanieje o co najmniej</div>
        <NumberRow id="w-pct" label="Procent" value={v.watch_min_drop_pct} onChange={(watch_min_drop_pct) => s.set({ watch_min_drop_pct })} suffix="%" step={0.5} max={90} />
        <NumberRow id="w-pln" label="I kwotę na osobę" value={v.watch_min_drop_pln} onChange={(watch_min_drop_pln) => s.set({ watch_min_drop_pln })} suffix="zł" step={10} />
        <div className="px-3.5 pt-3 text-xs font-semibold text-muted-foreground">Zapisane wyszukiwanie</div>
        <NumberRow
          id="good"
          label="Próg „dobra cena”"
          hint="Deal Score; 50 = cena typowa"
          value={v.good_deal_score}
          onChange={(good_deal_score) => s.set({ good_deal_score })}
          suffix="/100"
          max={100}
        />
        <NumberRow
          id="great"
          label="Próg „super okazja”"
          hint="Dla wyszukiwań „tylko super okazje”"
          value={v.great_deal_score}
          onChange={(great_deal_score) => s.set({ great_deal_score })}
          suffix="/100"
          max={100}
        />
        <NumberRow
          id="s-pct"
          label="Ponowne powiadomienie po spadku o"
          value={v.search_min_drop_pct}
          onChange={(search_min_drop_pct) => s.set({ search_min_drop_pct })}
          suffix="%"
          step={0.5}
          max={90}
        />
        <NumberRow id="s-pln" label="I kwotę na osobę" value={v.search_min_drop_pln} onChange={(search_min_drop_pln) => s.set({ search_min_drop_pln })} suffix="zł" step={10} />
        <NumberRow
          id="max"
          label="Maks. wiadomości na wyszukiwanie"
          hint="Na jeden import; reszta w jednej wiadomości zbiorczej"
          value={v.max_per_search}
          onChange={(max_per_search) => s.set({ max_per_search })}
          min={1}
          max={50}
        />
        <div className="px-3.5 pt-3 text-xs font-semibold text-muted-foreground">Błędy cenowe (ultratanie oferty)</div>
        <SwitchRow
          id="pe-on"
          label="Natychmiastowy alert"
          hint="Cena odstaje od rynku; przed wysłaniem sprawdzamy ją jeszcze raz w biurze"
          checked={v.price_error_alerts ?? true}
          onChange={(price_error_alerts) => s.set({ price_error_alerts })}
        />
        <NumberRow
          id="pe-pct"
          label="Taniej niż mediana podobnych ofert o"
          hint="Od 55% oznaczamy jako „możliwy błąd cenowy”"
          value={v.price_error_min_discount_pct ?? 40}
          onChange={(price_error_min_discount_pct) => s.set({ price_error_min_discount_pct })}
          suffix="%"
          min={25}
          max={90}
        />
        <SwitchRow
          id="pe-air"
          label="Tylko z moich lotnisk"
          hint="Gdy w profilu są ustawione lotniska"
          checked={v.price_error_my_airports_only ?? true}
          onChange={(price_error_my_airports_only) => s.set({ price_error_my_airports_only })}
        />
      </SettingsCard>
      <SaveBar dirty={s.dirty} saving={s.saving} error={s.error} savedAt={s.savedAt} onSave={s.save} onReset={s.reset} />
    </div>
  );
}

/** Założenia do "prawdziwego kosztu wyjazdu". */
export function TripCostSettingsForm() {
  const s = useServerSettings<TripCostSettings>('trip-cost', fetchTripCostSettings, saveTripCostSettings, [['trip-cost'], ['compare']]);
  const [newAirport, setNewAirport] = useState('');
  const [newCountry, setNewCountry] = useState('');
  if (s.query.isPending) return <Loading />;
  if (!s.value) return <LoadError what="koszty wyjazdu" />;
  const v = s.value;
  const setAirport = (name: string, patch: Partial<{ transport_round_trip_pln: number; parking_per_day_pln: number }>) =>
    s.set({ airports: { ...v.airports, [name]: { ...v.airports[name], ...patch } } });

  return (
    <div className="flex flex-col gap-2">
      <SettingsCard>
        <div className="flex flex-col gap-2 px-3.5 py-3">
          <span className="text-sm">Dojazd i parking przy lotnisku</span>
          {Object.keys(v.airports).length === 0 && <p className="text-xs text-muted-foreground">Dodaj lotnisko, z którego latasz, żeby doliczać dojazd.</p>}
          {Object.entries(v.airports).map(([name, a]) => (
            <div key={name} className="grid grid-cols-[1fr_auto_auto_auto] items-center gap-2 text-sm">
              <span className="truncate font-medium">{name}</span>
              <label className="flex items-center gap-1 text-xs text-muted-foreground">
                dojazd
                <Input type="number" min={0} className="h-8 w-20 text-right" value={a.transport_round_trip_pln} onChange={(e) => setAirport(name, { transport_round_trip_pln: Number(e.target.value) })} />
              </label>
              <label className="flex items-center gap-1 text-xs text-muted-foreground">
                parking/dobę
                <Input type="number" min={0} className="h-8 w-20 text-right" value={a.parking_per_day_pln} onChange={(e) => setAirport(name, { parking_per_day_pln: Number(e.target.value) })} />
              </label>
              <Button
                variant="ghost"
                size="icon"
                className="size-8 text-muted-foreground"
                aria-label={`Usuń ${name}`}
                onClick={() => {
                  const rest = { ...v.airports };
                  delete rest[name];
                  s.set({ airports: rest });
                }}
              >
                <Trash2 className="size-4" />
              </Button>
            </div>
          ))}
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const name = newAirport.trim();
              if (name && !v.airports[name]) s.set({ airports: { ...v.airports, [name]: { transport_round_trip_pln: 0, parking_per_day_pln: 0 } } });
              setNewAirport('');
            }}
          >
            <Input value={newAirport} onChange={(e) => setNewAirport(e.target.value)} placeholder="Lotnisko, dokładnie jak w ofertach (np. Katowice)" className="h-9" />
            <Button type="submit" variant="outline" size="sm">
              <Plus aria-hidden="true" />
              Dodaj
            </Button>
          </form>
        </div>
        <NumberRow
          id="bag"
          label="Bagaż rejestrowany"
          hint="Zwykle jest w cenie pakietu"
          value={v.checked_bag_per_person_pln}
          onChange={(checked_bag_per_person_pln) => s.set({ checked_bag_per_person_pln })}
          suffix="zł/os."
          step={10}
        />
        <NumberRow
          id="tips"
          label="Napiwki (domyślnie)"
          value={v.default_tips_per_person_per_day_pln}
          onChange={(default_tips_per_person_per_day_pln) => s.set({ default_tips_per_person_per_day_pln })}
          suffix="zł/os./dz."
        />
        <div className="flex flex-col gap-2 px-3.5 py-3">
          <span className="text-sm">Napiwki w wybranych krajach</span>
          {Object.entries(v.tips_per_person_per_day_pln).map(([country, amount]) => (
            <div key={country} className="flex items-center justify-between gap-2 text-sm">
              <span>{country}</span>
              <div className="flex items-center gap-1">
                <Input
                  type="number"
                  min={0}
                  className="h-8 w-20 text-right"
                  value={amount}
                  onChange={(e) => s.set({ tips_per_person_per_day_pln: { ...v.tips_per_person_per_day_pln, [country]: Number(e.target.value) } })}
                />
                <span className="w-16 text-xs text-muted-foreground">zł/os./dz.</span>
                <Button
                  variant="ghost"
                  size="icon"
                  className="size-8 text-muted-foreground"
                  aria-label={`Usuń ${country}`}
                  onClick={() => {
                    const rest = { ...v.tips_per_person_per_day_pln };
                    delete rest[country];
                    s.set({ tips_per_person_per_day_pln: rest });
                  }}
                >
                  <Trash2 className="size-4" />
                </Button>
              </div>
            </div>
          ))}
          <form
            className="flex gap-2"
            onSubmit={(e) => {
              e.preventDefault();
              const c = newCountry.trim();
              if (c) s.set({ tips_per_person_per_day_pln: { ...v.tips_per_person_per_day_pln, [c]: v.default_tips_per_person_per_day_pln } });
              setNewCountry('');
            }}
          >
            <Input value={newCountry} onChange={(e) => setNewCountry(e.target.value)} placeholder="Kraj" className="h-9" />
            <Button type="submit" variant="outline" size="sm">
              <Plus aria-hidden="true" />
              Dodaj
            </Button>
          </form>
        </div>
        <NumberRow id="extra" label="Inne koszty" hint="Np. dodatkowe ubezpieczenie" value={v.extra_per_person_pln} onChange={(extra_per_person_pln) => s.set({ extra_per_person_pln })} suffix="zł/os." step={10} />
        <SwitchRow id="visa" label="Doliczaj wizy" hint="Np. Egipt 30 USD/os." checked={v.include_visa} onChange={(include_visa) => s.set({ include_visa })} />
        <SwitchRow id="taxes" label="Doliczaj opłaty lokalne" hint="Np. opłata klimatyczna w Grecji" checked={v.include_local_taxes} onChange={(include_local_taxes) => s.set({ include_local_taxes })} />
      </SettingsCard>
      <SaveBar dirty={s.dirty} saving={s.saving} error={s.error} savedAt={s.savedAt} onSave={s.save} onReset={s.reset} />
    </div>
  );
}

