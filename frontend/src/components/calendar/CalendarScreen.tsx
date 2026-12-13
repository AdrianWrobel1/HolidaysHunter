'use client';

import { useQuery } from '@tanstack/react-query';
import { useMemo, useState } from 'react';

import { CountryPicker } from '@/components/search/CountryPicker';
import { Chip } from '@/components/ui/chip';
import { fetchCalendar, fetchFilterOptions, type CalendarParams } from '@/lib/api';
import { formatPrice, mealLabel } from '@/lib/format';
import { useUserPreferences } from '@/lib/value';
import { CalendarGrid, CheapestDates } from './CalendarGrid';

const NIGHTS = [
  { label: 'Dowolnie', min: undefined, max: undefined },
  { label: '3–5 nocy', min: 3, max: 5 },
  { label: '7–8 nocy', min: 7, max: 8 },
  { label: '10–11 nocy', min: 10, max: 11 },
  { label: '13–15 nocy', min: 13, max: 15 },
];

/** Kalendarz najtańszych terminów: dzień wylotu × lotnisko, dowolny hotel spełniający filtry. */
export function CalendarScreen() {
  const { loaded, isError } = useUserPreferences();
  // filtry startują od profilu, więc czekamy, aż się wczyta
  if (!loaded && !isError) return <div className="h-96 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />;
  return <CalendarInner />;
}

function CalendarInner() {
  const { prefs } = useUserPreferences();
  const options = useQuery({ queryKey: ['filter-options'], queryFn: fetchFilterOptions, staleTime: 10 * 60_000 });
  const [countries, setCountries] = useState<string[]>(prefs.countries);
  const [airports, setAirports] = useState<string[]>(prefs.home_airports);
  const [nights, setNights] = useState(() =>
    Math.max(0, NIGHTS.findIndex((x) => x.min === (prefs.nights_min ?? undefined) && x.max === (prefs.nights_max ?? undefined))),
  );
  const [meals, setMeals] = useState<string[]>(prefs.meals);
  const [starsMin, setStarsMin] = useState<number | undefined>();
  const [party, setParty] = useState(true);

  const params: CalendarParams = useMemo(
    () => ({
      country: countries.length ? countries : undefined,
      departure_city: airports.length ? airports : undefined,
      meal_type: meals.length ? meals : undefined,
      nights_min: NIGHTS[nights].min,
      nights_max: NIGHTS[nights].max,
      stars_min: starsMin,
      adults: party ? prefs.adults : undefined,
      children: party ? prefs.children : undefined,
    }),
    [countries, airports, meals, nights, starsMin, party, prefs.adults, prefs.children],
  );
  const q = useQuery({ queryKey: ['calendar', params], queryFn: () => fetchCalendar(params) });
  const allAirports = options.data?.departure_cities ?? [];
  const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
  const cells = q.data?.cells ?? [];
  const min = cells.length ? Math.min(...cells.map((c) => c.min_pp)) : null;

  return (
    <div className="flex flex-col gap-5 lg:grid lg:grid-cols-[300px_minmax(0,1fr)] lg:items-start lg:gap-8">
      <aside className="flex flex-col gap-4 rounded-2xl border border-border bg-card p-4 lg:sticky lg:top-6">
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Kraje (puste = wszystkie)</span>
          <CountryPicker options={options.data?.countries ?? []} counts={options.data?.country_counts} selected={countries} onChange={setCountries} />
        </div>
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Lotniska (puste = wszystkie)</span>
          <div className="flex flex-wrap gap-1.5">
            {allAirports.map((a) => (
              <Chip key={a} className="h-8 text-xs" selected={airports.includes(a)} onClick={() => setAirports(toggle(airports, a))}>
                {a}
              </Chip>
            ))}
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Długość</span>
          <div className="flex flex-wrap gap-1.5">
            {NIGHTS.map((n, i) => (
              <Chip key={n.label} className="h-8 text-xs" selected={nights === i} onClick={() => setNights(i)}>
                {n.label}
              </Chip>
            ))}
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Wyżywienie i standard</span>
          <div className="flex flex-wrap gap-1.5">
            {['all_inclusive', 'half_board', 'bed_and_breakfast'].map((m) => (
              <Chip key={m} className="h-8 text-xs" selected={meals.includes(m)} onClick={() => setMeals(toggle(meals, m))}>
                {mealLabel(m, 'short')}
              </Chip>
            ))}
            {[3, 4, 5].map((s) => (
              <Chip key={s} className="h-8 text-xs" selected={starsMin === s} onClick={() => setStarsMin(starsMin === s ? undefined : s)}>
                {s}★+
              </Chip>
            ))}
          </div>
        </div>
        <Chip className="h-8 self-start text-xs" selected={party} onClick={() => setParty(!party)}>
          Tylko dla {prefs.adults} dor.{prefs.children ? ` + ${prefs.children} dz.` : ''}
        </Chip>
      </aside>

      <section className="flex min-w-0 flex-col gap-3">
        <p className="text-sm text-muted-foreground" aria-live="polite">
          {q.isPending
            ? 'Liczę najtańsze terminy…'
            : q.isError
              ? `Nie udało się: ${q.error.message}`
              : `${q.data?.dates.length ?? 0} dni wylotu · ${q.data?.offers_considered.toLocaleString('pl-PL') ?? 0} ofert${min !== null ? ` · od ${formatPrice(min)} / os.` : ''}${q.data?.truncated ? ' · pokazujemy pierwsze 40 tys. ofert, zawęź filtry' : ''}`}
        </p>
        {cells.length > 0 && <CheapestDates cells={cells} />}
        {q.isPending ? (
          <div className="h-96 animate-pulse rounded-2xl border border-border bg-card" />
        ) : (
          <CalendarGrid cells={cells} showHotel emptyText="Brak ofert dla tych filtrów. Poluzuj kraj, lotnisko albo długość." />
        )}
        <p className="text-xs text-muted-foreground">Cena za osobę, najtańszy hotel w danym dniu. Zielone: najtańsze 20% terminów. Kliknij cenę, żeby otworzyć ofertę.</p>
      </section>
    </div>
  );
}
