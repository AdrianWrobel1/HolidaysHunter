'use client';

import { useQuery } from '@tanstack/react-query';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { Flame, Sparkles, Timer } from 'lucide-react';

import { ForMe } from './ForMe';

import { OfferListCard, OfferListCardSkeleton } from '@/components/offers/OfferListCard';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { fetchDealsForMe, fetchFilterOptions, fetchLastMinute, fetchTopDeals } from '@/lib/api';
import { useUserPreferences } from '@/lib/value';
import { mealLabel } from '@/lib/format';
import { cn } from '@/lib/utils';

type Tab = 'me' | 'top' | 'last';

const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
const num = (v: string | null) => (v && Number(v) > 0 ? Number(v) : undefined);

/** Okazje (najwyższy Deal Score) i radar last minute. Filtry w adresie, żeby dało się wrócić i udostępnić. */
export function DealsScreen() {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const w = sp.get('widok');
  const tab: Tab = w === 'last' ? 'last' : w === 'top' ? 'top' : 'me';
  const countries = sp.getAll('kraj');
  const airports = sp.getAll('wylot');
  const meals = sp.getAll('wyzywienie');
  const minScore = num(sp.get('min')) ?? 62;
  const days = num(sp.get('dni')) ?? 14;
  const priceMax = num(sp.get('cena_do'));
  const adults = num(sp.get('dorosli'));
  const starsMin = num(sp.get('gwiazdki'));

  const set = (patch: Record<string, string | string[] | number | undefined>) => {
    const next = new URLSearchParams(sp.toString());
    Object.entries(patch).forEach(([k, v]) => {
      next.delete(k);
      if (Array.isArray(v)) v.forEach((x) => next.append(k, x));
      else if (v !== undefined && v !== '') next.set(k, String(v));
    });
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  };

  const options = useQuery({ queryKey: ['filter-options'], queryFn: fetchFilterOptions, staleTime: 10 * 60_000 });
  const csv = (l: string[]) => (l.length ? l.join(',') : undefined);
  const top = useQuery({
    queryKey: ['deals-top', countries, airports, minScore, adults],
    queryFn: () => fetchTopDeals({ country: csv(countries), departure_city: csv(airports), min_score: minScore, adults, limit: 60 }),
    enabled: tab === 'top',
  });
  const last = useQuery({
    queryKey: ['deals-last', countries, airports, meals, days, priceMax, adults, starsMin],
    queryFn: () =>
      fetchLastMinute({
        days,
        country: csv(countries),
        departure_city: csv(airports),
        meal_type: csv(meals),
        max_price_per_person: priceMax,
        adults,
        min_stars: starsMin,
        limit: 60,
      }),
    enabled: tab === 'last',
  });
  const user = useUserPreferences();
  const forMe = useQuery({
    queryKey: ['deals-for-me'],
    queryFn: () => fetchDealsForMe(60),
    enabled: tab === 'me' && user.prefs.onboarded,
  });
  const q = tab === 'top' ? top : last;

  return (
    <div className="flex flex-col gap-4">
      <div role="tablist" aria-label="Rodzaj okazji" className="grid w-full grid-cols-3 gap-1 rounded-xl bg-secondary p-1 sm:w-auto sm:self-start">
        {[
          { v: 'me' as const, label: 'Dla Ciebie', icon: Sparkles },
          { v: 'top' as const, label: 'Wszystkie', icon: Flame },
          { v: 'last' as const, label: 'Last minute', icon: Timer },
        ].map(({ v, label, icon: Icon }) => (
          <button
            key={v}
            type="button"
            role="tab"
            aria-selected={tab === v}
            onClick={() => set({ widok: v === 'me' ? undefined : v })}
            className={cn(
              'flex h-10 items-center justify-center gap-1.5 whitespace-nowrap rounded-lg px-2 text-sm font-medium text-muted-foreground sm:px-4',
              tab === v && 'bg-card text-foreground shadow-sm',
            )}
          >
            <Icon className="size-4" aria-hidden="true" />
            {label}
          </button>
        ))}
      </div>

      {tab === 'me' ? (
        <ForMe user={user} q={forMe} />
      ) : (
      <>
      <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-xs font-semibold text-muted-foreground">Kraj</span>
          {(options.data?.countries ?? []).map((c) => (
            <Chip key={c} className="h-8 px-2.5 text-xs" selected={countries.includes(c)} onClick={() => set({ kraj: toggle(countries, c) })}>
              {c}
            </Chip>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-xs font-semibold text-muted-foreground">Wylot z</span>
          {(options.data?.departure_cities ?? []).map((c) => (
            <Chip key={c} className="h-8 px-2.5 text-xs" selected={airports.includes(c)} onClick={() => set({ wylot: toggle(airports, c) })}>
              {c}
            </Chip>
          ))}
        </div>
        <div className="flex flex-wrap items-end gap-3">
          {tab === 'top' ? (
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="mr-1 text-xs font-semibold text-muted-foreground">Próg</span>
              {[
                { v: 62, label: 'Dobra cena 62+' },
                { v: 70, label: '70+' },
                { v: 80, label: 'Super okazja 80+' },
              ].map((o) => (
                <Chip key={o.v} className="h-8 px-2.5 text-xs" selected={minScore === o.v} onClick={() => set({ min: o.v === 62 ? undefined : o.v })}>
                  {o.label}
                </Chip>
              ))}
            </div>
          ) : (
            <>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="mr-1 text-xs font-semibold text-muted-foreground">Wylot w ciągu</span>
                {[3, 7, 14, 21, 30].map((d) => (
                  <Chip key={d} className="h-8 px-2.5 text-xs" selected={days === d} onClick={() => set({ dni: d === 14 ? undefined : d })}>
                    {d} dni
                  </Chip>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="mr-1 text-xs font-semibold text-muted-foreground">Wyżywienie</span>
                {(options.data?.meal_types ?? []).filter((m) => m !== 'unknown').map((m) => (
                  <Chip key={m} className="h-8 px-2.5 text-xs" selected={meals.includes(m)} onClick={() => set({ wyzywienie: toggle(meals, m) })}>
                    {mealLabel(m, 'short')}
                  </Chip>
                ))}
              </div>
              <div className="flex flex-wrap items-center gap-1.5">
                <span className="mr-1 text-xs font-semibold text-muted-foreground">Hotel</span>
                {[3, 4, 5].map((s) => (
                  <Chip key={s} className="h-8 px-2.5 text-xs" selected={starsMin === s} onClick={() => set({ gwiazdki: starsMin === s ? undefined : s })}>
                    {s}★+
                  </Chip>
                ))}
              </div>
              <label className="flex items-center gap-2 text-xs font-semibold text-muted-foreground">
                Cena do (os.)
                <Input
                  type="number"
                  inputMode="numeric"
                  min={0}
                  step={100}
                  className="h-8 w-28"
                  key={`p${priceMax ?? ''}`}
                  defaultValue={priceMax ?? ''}
                  onBlur={(e) => set({ cena_do: e.target.value || undefined })}
                  onKeyDown={(e) => e.key === 'Enter' && set({ cena_do: (e.target as HTMLInputElement).value || undefined })}
                />
              </label>
            </>
          )}
          <label className="flex items-center gap-2 text-xs font-semibold text-muted-foreground">
            Dorośli
            <Input
              type="number"
              inputMode="numeric"
              min={1}
              max={9}
              className="h-8 w-16"
              key={`a${adults ?? ''}`}
              defaultValue={adults ?? ''}
              onBlur={(e) => set({ dorosli: e.target.value || undefined })}
              onKeyDown={(e) => e.key === 'Enter' && set({ dorosli: (e.target as HTMLInputElement).value || undefined })}
            />
          </label>
        </div>
      </div>

      <p className="text-sm text-muted-foreground" aria-live="polite">
        {q.isPending
          ? 'Szukam…'
          : q.data
            ? `${q.data.length} ofert. ${tab === 'top' ? 'Jedna na hotel i termin, tylko sprawdzone ceny.' : 'Najlepsze wyloty w najbliższych dniach.'}`
            : ''}
      </p>

      {q.isError ? (
        <div role="alert" className="rounded-2xl border border-border bg-card p-5 text-sm">
          Nie udało się pobrać okazji. Sprawdź, czy serwer działa.
        </div>
      ) : q.isPending ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {Array.from({ length: 6 }, (_, i) => (
            <OfferListCardSkeleton key={i} grid />
          ))}
        </div>
      ) : q.data.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-input bg-card p-5 text-sm text-muted-foreground">
          {tab === 'top'
            ? 'Brak ofert powyżej tego progu. Obniż próg albo poczekaj na kolejny import (ocena potrzebuje kilku podobnych ofert do porównania).'
            : 'Brak wylotów w tym oknie. Wydłuż okno albo usuń część filtrów.'}
        </div>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {q.data.map(({ offer, reasons }) => (
            <li key={offer.id}>
              <OfferListCard offer={offer} variant="grid" reasons={reasons} />
            </li>
          ))}
        </ul>
      )}
      </>
      )}
    </div>
  );
}
