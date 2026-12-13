'use client';

import { useMutation, useQuery } from '@tanstack/react-query';
import { CalendarHeart, Check, Info, Minus, Plus, Save } from 'lucide-react';
import { useDeferredValue, useMemo, useState } from 'react';

import { OfferListCard, OfferListCardSkeleton } from '@/components/offers/OfferListCard';
import { CountryPicker } from '@/components/search/CountryPicker';
import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { fetchFilterOptions } from '@/lib/api';
import { formatDateRange, formatPrice } from '@/lib/format';
import { useUserPreferences } from '@/lib/value';
import {
  DEFAULT_VACATION,
  VOIVODESHIPS,
  WEEKDAYS,
  daysLabel,
  fetchVacationPlan,
  type TripFit,
  type VacationQuery,
  type VacationWindow,
} from '@/lib/vacation';
import { cn } from '@/lib/utils';
import type { VacationPrefs } from '@/types/api';

const NIGHTS = [
  { label: '3–5 nocy', min: 3, max: 5 },
  { label: '6–8 nocy', min: 6, max: 8 },
  { label: '9–11 nocy', min: 9, max: 11 },
  { label: '12–14 nocy', min: 12, max: 14 },
  { label: 'Dowolnie', min: 2, max: 21 },
];

const SORTS: { key: VacationQuery['sort']; label: string }[] = [
  { key: 'ratio', label: 'Najwięcej wolnego za dzień urlopu' },
  { key: 'rest', label: 'Najdłuższy wypoczynek' },
  { key: 'price', label: 'Najtańsze' },
  { key: 'leave', label: 'Najmniej urlopu' },
];

export function VacationScreen() {
  const { loaded, isError } = useUserPreferences();
  if (!loaded && !isError) return <div className="h-96 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />;
  return <VacationInner />;
}

function VacationInner() {
  const { prefs, save } = useUserPreferences();
  const options = useQuery({ queryKey: ['filter-options'], queryFn: fetchFilterOptions, staleTime: 10 * 60_000 });
  const [v, setV] = useState<VacationPrefs>({ ...DEFAULT_VACATION, ...(prefs.vacation ?? {}) });
  const [nights, setNights] = useState(1);
  const [countries, setCountries] = useState<string[]>(prefs.countries);
  const [airports, setAirports] = useState<string[]>(prefs.home_airports);
  const [party, setParty] = useState(true);
  const [sort, setSort] = useState<VacationQuery['sort']>('ratio');
  const [windowSort, setWindowSort] = useState<VacationQuery['window_sort']>('ratio');
  const [picked, setPicked] = useState<VacationWindow | null>(null);
  const [saved, setSaved] = useState(false);
  const [allWindows, setAllWindows] = useState(false);
  const set = (patch: Partial<VacationPrefs>) => {
    setV((old) => ({ ...old, ...patch }));
    setSaved(false);
    setPicked(null);
  };

  const query: VacationQuery = useMemo(
    () => ({
      ...v,
      nights_min: NIGHTS[nights].min,
      nights_max: NIGHTS[nights].max,
      countries,
      departure_cities: airports,
      meal_types: [],
      adults: party ? prefs.adults : null,
      children: party ? prefs.children : null,
      price_max_pp: prefs.budget_pp_max,
      sort,
      window_sort: windowSort,
      limit: 120,
    }),
    [v, nights, countries, airports, party, prefs.adults, prefs.children, prefs.budget_pp_max, sort, windowSort],
  );
  // okna liczymy zawsze dla całego zakresu; oferty: dla wybranego okna (na serwerze, przed limitem)
  const offersQuery: VacationQuery = useMemo(
    () => (picked ? { ...query, window_start: picked.start, window_end: picked.end } : query),
    [query, picked],
  );
  const deferredWindows = useDeferredValue(query);
  const deferredOffers = useDeferredValue(offersQuery);
  const plan = useQuery({ queryKey: ['vacation-plan', deferredWindows], queryFn: () => fetchVacationPlan(deferredWindows) });
  const picks = useQuery({
    queryKey: ['vacation-plan', deferredOffers],
    queryFn: () => fetchVacationPlan(deferredOffers),
    enabled: !!picked,
  });
  const offerPlan = picked ? picks : plan;
  const saveSchedule = useMutation({
    mutationFn: () => save.mutateAsync({ ...prefs, vacation: v }),
    onSuccess: () => setSaved(true),
  });

  const offers = offerPlan.data?.offers ?? [];
  const toggle = (list: string[], x: string) => (list.includes(x) ? list.filter((y) => y !== x) : [...list, x]);

  return (
    <div className="flex flex-col gap-5 lg:grid lg:grid-cols-[320px_minmax(0,1fr)] lg:items-start lg:gap-8">
      <aside className="flex flex-col gap-4 rounded-2xl border border-border bg-card p-4 lg:sticky lg:top-6">
        <div className="flex items-center justify-between gap-3">
          <span id="leave-label" className="text-sm font-semibold">
            Dni urlopu na wyjazd
          </span>
          <div className="flex items-center gap-1" role="group" aria-labelledby="leave-label">
            <Button variant="outline" size="icon" aria-label="Mniej" onClick={() => set({ leave_days: Math.max(0, v.leave_days - 1) })}>
              <Minus aria-hidden="true" />
            </Button>
            <span className="tabular w-8 text-center text-lg font-semibold" aria-live="polite">
              {v.leave_days}
            </span>
            <Button variant="outline" size="icon" aria-label="Więcej" onClick={() => set({ leave_days: Math.min(30, v.leave_days + 1) })}>
              <Plus aria-hidden="true" />
            </Button>
          </div>
        </div>

        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Pracuję w dni</span>
          <div className="flex flex-wrap gap-1.5">
            {WEEKDAYS.map((d, i) => (
              <Chip
                key={d}
                className="h-8 w-10 justify-center px-0 text-xs"
                selected={v.workdays.includes(i)}
                onClick={() => set({ workdays: v.workdays.includes(i) ? v.workdays.filter((x) => x !== i) : [...v.workdays, i].sort() })}
              >
                {d}
              </Chip>
            ))}
          </div>
        </div>

        <label className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Województwo (ferie zimowe)</span>
          <select
            className="h-10 rounded-lg border border-input bg-card px-3 text-sm"
            value={v.voivodeship ?? ''}
            onChange={(e) => set({ voivodeship: e.target.value || null })}
          >
            <option value="">nie wybrano</option>
            {VOIVODESHIPS.map((w) => (
              <option key={w} value={w}>
                {w}
              </option>
            ))}
          </select>
        </label>

        <label className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Kończę pracę o (wylot po pracy nie kosztuje dnia urlopu)</span>
          <Input type="time" className="h-10 w-32" value={v.work_end ?? ''} onChange={(e) => set({ work_end: e.target.value || null })} />
        </label>

        <ToggleRow label="Dzień wolny po powrocie" checked={v.buffer_after_return} onChange={(x) => set({ buffer_after_return: x })} />
        <ToggleRow
          label="Tylko w wolne od szkoły"
          hint="ferie, przerwy świąteczne, wakacje"
          checked={v.school_only}
          onChange={(x) => set({ school_only: x })}
        />
        <ToggleRow label="Święta państwowe mam wolne" checked={v.holidays_off} onChange={(x) => set({ holidays_off: x })} />

        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Długość wyjazdu</span>
          <div className="flex flex-wrap gap-1.5">
            {NIGHTS.map((n, i) => (
              <Chip key={n.label} className="h-8 text-xs" selected={nights === i} onClick={() => { setNights(i); setPicked(null); }}>
                {n.label}
              </Chip>
            ))}
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Kraje (puste = wszystkie)</span>
          <CountryPicker options={options.data?.countries ?? []} counts={options.data?.country_counts} selected={countries} onChange={setCountries} dense />
        </div>
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Lotniska (puste = wszystkie)</span>
          <div className="flex flex-wrap gap-1.5">
            {(options.data?.departure_cities ?? []).map((a) => (
              <Chip key={a} className="h-8 text-xs" selected={airports.includes(a)} onClick={() => setAirports(toggle(airports, a))}>
                {a}
              </Chip>
            ))}
          </div>
        </div>
        <Chip className="h-8 self-start text-xs" selected={party} onClick={() => setParty(!party)}>
          Tylko dla {prefs.adults} dor.{prefs.children ? ` + ${prefs.children} dz.` : ''}
        </Chip>
        <Button variant="outline" onClick={() => saveSchedule.mutate()} disabled={saveSchedule.isPending}>
          {saved ? <Check aria-hidden="true" /> : <Save aria-hidden="true" />}
          {saved ? 'Zapisane w profilu' : 'Zapamiętaj mój grafik'}
        </Button>
      </aside>

      <section className="flex min-w-0 flex-col gap-5">
        {plan.data?.notes.map((n) => (
          <p key={n} className="flex items-start gap-2 rounded-xl bg-secondary px-3 py-2 text-sm">
            <Info className="mt-0.5 size-4 flex-none" aria-hidden="true" />
            {n}
          </p>
        ))}

        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[15px] font-semibold">Najlepsze terminy na {daysLabel(v.leave_days)} urlopu</h2>
            <div className="flex gap-1.5">
              <Chip className="h-7 text-xs" selected={windowSort === 'ratio'} onClick={() => setWindowSort('ratio')}>
                najlepszy przelicznik
              </Chip>
              <Chip className="h-7 text-xs" selected={windowSort === 'length'} onClick={() => setWindowSort('length')}>
                najdłużej
              </Chip>
            </div>
          </div>
          {plan.isPending ? (
            <div className="h-28 animate-pulse rounded-2xl border border-border bg-card" />
          ) : plan.isError ? (
            <p role="alert" className="text-sm text-destructive">
              Nie udało się policzyć: {plan.error.message}
            </p>
          ) : plan.data.windows.length === 0 ? (
            <p className="rounded-2xl border border-dashed border-input bg-card p-4 text-sm text-muted-foreground">
              Brak terminów dla tych ustawień. Dodaj dzień urlopu albo wybierz krótszy wyjazd.
            </p>
          ) : (
            <ul className="grid gap-2 sm:grid-cols-2 xl:grid-cols-3">
              {plan.data.windows.map((w, i) => (
                <li key={w.start} className={cn(!allWindows && i >= 4 && 'hidden sm:block')}>
                  <WindowCard w={w} active={picked?.start === w.start} onClick={() => setPicked(picked?.start === w.start ? null : w)} />
                </li>
              ))}
            </ul>
          )}
          {!allWindows && (plan.data?.windows.length ?? 0) > 4 && (
            <Button variant="ghost" size="sm" className="self-start sm:hidden" onClick={() => setAllWindows(true)}>
              Pokaż wszystkie terminy ({plan.data?.windows.length})
            </Button>
          )}
        </div>

        <div className="flex flex-col gap-2">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="text-[15px] font-semibold">
              {picked ? `Oferty w terminie ${formatDateRange(picked.start, picked.end)}` : 'Oferty, które mieszczą się w urlopie'}
            </h2>
            {picked && (
              <Button variant="ghost" size="sm" onClick={() => setPicked(null)}>
                Pokaż wszystkie
              </Button>
            )}
          </div>
          <div className="flex flex-wrap gap-1.5">
            {SORTS.map((s) => (
              <Chip key={s.key} className="h-8 text-xs" selected={sort === s.key} onClick={() => setSort(s.key)}>
                {s.label}
              </Chip>
            ))}
          </div>
          {offerPlan.data && (
            <p className="text-xs text-muted-foreground" aria-live="polite">
              {offerPlan.data.offers_fitting.toLocaleString('pl-PL')} z {offerPlan.data.offers_considered.toLocaleString('pl-PL')} ofert mieści się w urlopie
              {offerPlan.data.truncated ? ' · przejrzeliśmy pierwsze 20 tys., zawęź filtry' : ''}
            </p>
          )}
          {offerPlan.isPending ? (
            <div className="flex flex-col gap-2">
              {[0, 1, 2].map((i) => (
                <OfferListCardSkeleton key={i} />
              ))}
            </div>
          ) : offers.length === 0 ? (
            <p className="rounded-2xl border border-dashed border-input bg-card p-4 text-sm text-muted-foreground">
              {picked ? 'W tym terminie nie mamy jeszcze ofert spełniających filtry.' : 'Brak ofert spełniających filtry.'}
            </p>
          ) : (
            <ul className="flex flex-col gap-3">
              {offers.map(({ offer, fit }) => (
                <li key={offer.id} className="flex flex-col gap-1">
                  <OfferListCard offer={offer} />
                  <FitStrip fit={fit} />
                </li>
              ))}
            </ul>
          )}
          <p className="text-xs text-muted-foreground">
            Dni urlopu to Twoje dni pracy od dnia wylotu do dnia powrotu. Dni wolnego z rzędu obejmują przyległe weekendy i święta.
            Pełne dni wypoczynku liczymy z godzin lotów (bez nich: liczba nocy). Ferie: oficjalne daty MEN na rok szkolny 2026/27.
          </p>
        </div>
      </section>
    </div>
  );
}

function ToggleRow({ label, hint, checked, onChange }: { label: string; hint?: string; checked: boolean; onChange: (v: boolean) => void }) {
  return (
    <label className="flex items-center justify-between gap-3">
      <span className="flex flex-col text-sm">
        {label}
        {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
      </span>
      <Switch checked={checked} onCheckedChange={onChange} />
    </label>
  );
}

function WindowCard({ w, active, onClick }: { w: VacationWindow; active: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        'flex h-full w-full flex-col gap-1 rounded-2xl border bg-card p-3 text-left transition-shadow hover:shadow-md',
        active ? 'border-primary ring-2 ring-primary/30' : 'border-border',
      )}
    >
      <span className="flex items-center gap-1.5 text-[15px] font-semibold">
        <CalendarHeart className="size-4 text-primary" aria-hidden="true" />
        {formatDateRange(w.start, w.end)}
      </span>
      <span className="text-sm">
        <b>{daysLabel(w.days_off)} wolnego</b> za {daysLabel(w.leave_days)} urlopu
      </span>
      {w.holidays.length > 0 && <span className="line-clamp-1 text-xs text-muted-foreground">{w.holidays.join(', ')}</span>}
      <span className="mt-auto pt-1 text-xs">
        {w.offers_count > 0 ? (
          <>
            {w.offers_count} ofert, od <b>{formatPrice(w.cheapest_pp)}</b>/os.
          </>
        ) : (
          <span className="text-muted-foreground">brak ofert w bazie</span>
        )}
      </span>
    </button>
  );
}

function FitStrip({ fit }: { fit: TripFit }) {
  return (
    <div className="flex flex-col gap-0.5 rounded-xl bg-secondary/70 px-3 py-2 text-xs">
      <span className="flex flex-wrap gap-x-3 gap-y-0.5">
        <span>
          Urlop: <b>{fit.leave_days === 0 ? 'nie trzeba' : daysLabel(fit.leave_days)}</b>
        </span>
        <span>
          Wolne z rzędu: <b>{daysLabel(fit.days_off)}</b> ({formatDateRange(fit.block_start, fit.block_end)})
        </span>
        <span>
          Wypoczynek: <b>{daysLabel(fit.rest_days)}</b>
          {!fit.flight_times_known && ' (bez godzin lotów)'}
        </span>
        {fit.leave_days > 0 && (
          <span className="font-semibold text-value">{String(fit.ratio).replace('.', ',')} dnia wolnego za 1 dzień urlopu</span>
        )}
      </span>
      {fit.holidays.length > 0 && <span className="text-muted-foreground">Święta: {fit.holidays.join(', ')}</span>}
      {fit.notes.map((n) => (
        <span key={n} className="text-muted-foreground">
          {n}
        </span>
      ))}
    </div>
  );
}
