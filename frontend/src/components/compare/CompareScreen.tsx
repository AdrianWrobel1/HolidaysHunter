'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { Trophy, X } from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { Button } from '@/components/ui/button';
import { fetchCompare } from '@/lib/api';
import { useCompare } from '@/lib/compare';
import { formatDateRange, formatNights, formatPrice, mealLabel, placeLabel, providerLabel } from '@/lib/format';
import { cn } from '@/lib/utils';
import { weatherFit } from '@/lib/personal';
import { useUserPreferences } from '@/lib/value';
import type { CompareEntry, WeatherPrefs } from '@/types/api';

const fmt1 = (n: number | null | undefined, unit = '') =>
  n === null || n === undefined ? '–' : `${n.toLocaleString('pl-PL', { maximumFractionDigits: 1 })}${unit}`;

interface Row {
  label: string;
  /** klucz z `best` serwera albo funkcja wybierająca zwycięzcę po stronie aplikacji */
  best?: string | ((offers: CompareEntry[]) => string | null);
  value: (e: CompareEntry) => React.ReactNode;
}

/** Najlepiej dopasowana pogoda wg profilu (a nie „najcieplej”). */
function weatherRows(prefs: WeatherPrefs): Row[] {
  const fit = (e: CompareEntry) => weatherFit(e.weather, prefs);
  return [
    {
      label: 'Pogoda dla Ciebie',
      best: (offers) => {
        const scored = offers.map((e) => ({ id: e.offer.id, s: fit(e)?.score ?? -1 })).filter((x) => x.s >= 0);
        if (scored.length < 2) return null;
        const top = Math.max(...scored.map((x) => x.s));
        return scored.filter((x) => x.s === top).length === 1 ? scored.find((x) => x.s === top)!.id : null;
      },
      value: (e) => {
        const f = fit(e);
        return f ? <span title={f.reasons.join(' · ')}>{f.score}/100 · {f.label.replace('Pogoda ', '')}</span> : '–';
      },
    },
  ];
}

const ROWS: Row[] = [
  { label: 'Termin', value: (e) => `${formatDateRange(e.offer.departure_date, e.offer.return_date)} · ${formatNights(e.offer.duration_nights)}` },
  { label: 'Wylot z', value: (e) => e.offer.departure_city },
  { label: 'Wyżywienie', value: (e) => mealLabel(e.offer.meal_type) },
  { label: 'Standard', value: (e) => (e.offer.hotel_stars ? `${e.offer.hotel_stars}★` : '–') },
  { label: 'Cena pakietu / os.', best: 'lowest_package_price_per_person', value: (e) => formatPrice(e.offer.price_per_person) },
  { label: 'Prawdziwy koszt / os.', best: 'lowest_real_cost_per_person', value: (e) => formatPrice(e.trip_cost.total_per_person) },
  { label: 'Koszt / os. / noc', best: 'lowest_real_cost_per_night', value: (e) => formatPrice(e.real_cost_per_person_per_night) },
  { label: 'Najdłuższy pobyt', best: 'most_nights', value: (e) => formatNights(e.offer.duration_nights) },
  {
    label: 'Opinie gości',
    best: 'best_reviews',
    value: (e) => (e.reviews.has_data ? `${fmt1(e.reviews.rating)}/10${e.reviews.review_count ? ` (${e.reviews.review_count})` : ''}` : '–'),
  },
  { label: 'Temp. powietrza', value: (e) => (e.weather.available ? fmt1(e.weather.air_temp_max, '°C') : '–') },
  { label: 'Temp. morza', value: (e) => (e.weather.available ? fmt1(e.weather.sea_temp, '°C') : '–') },
  { label: 'Dni z deszczem', best: 'fewest_rainy_days', value: (e) => (e.weather.available ? fmt1(e.weather.rainy_days) : '–') },
  {
    label: 'Plusy',
    value: (e) => (
      <ul className="flex flex-col gap-0.5 text-xs">
        {e.reviews.pros.slice(0, 3).map((p) => (
          <li key={p}>+ {p}</li>
        ))}
      </ul>
    ),
  },
  {
    label: 'Minusy',
    value: (e) => (
      <ul className="flex flex-col gap-0.5 text-xs">
        {e.reviews.cons.slice(0, 3).map((p) => (
          <li key={p}>− {p}</li>
        ))}
      </ul>
    ),
  },
];

const weatherIndex = ROWS.findIndex((r) => r.label === 'Temp. powietrza');

export function CompareScreen() {
  const compare = useCompare();
  const ids = compare.ids;
  const { prefs } = useUserPreferences();
  const q = useQuery({ queryKey: ['compare', ids], queryFn: () => fetchCompare(ids), enabled: ids.length >= 2 });

  if (ids.length < 2) {
    return (
      <div className="rounded-2xl border border-dashed border-input bg-card p-5 text-sm text-muted-foreground">
        {ids.length === 1 ? 'Wybrano 1 ofertę. ' : ''}
        Dodaj co najmniej 2 oferty przyciskiem „Porównaj” na stronie oferty albo ikoną porównania na kafelku w wynikach (na komputerze).{' '}
        <Link href="/" className="font-semibold text-primary hover:underline">
          Przejdź do wyszukiwarki
        </Link>
      </div>
    );
  }

  if (q.isPending) return <div className="h-96 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie porównania" />;
  if (q.isError || !q.data) {
    return (
      <div role="alert" className="flex flex-col items-start gap-3 rounded-2xl border border-border bg-card p-5 text-sm">
        <p>Nie udało się porównać ofert: {q.error?.message}</p>
        <Button variant="outline" size="sm" onClick={() => compare.clear()}>
          Wyczyść porównanie
        </Button>
      </div>
    );
  }

  const { offers, best } = q.data;
  const rows = [...ROWS.slice(0, weatherIndex), ...weatherRows(prefs.weather), ...ROWS.slice(weatherIndex)];
  const cols = `minmax(140px,180px) repeat(${offers.length}, minmax(200px,1fr))`;

  return (
    <div className="flex flex-col gap-3">
      <div className="flex justify-end">
        <Button variant="ghost" size="sm" onClick={() => compare.clear()}>
          Wyczyść porównanie
        </Button>
      </div>
      <div className="overflow-x-auto rounded-2xl border border-border bg-card">
        <div className="grid" style={{ gridTemplateColumns: cols }}>
          <div className="sticky left-0 z-10 border-b border-border bg-card" />
          {offers.map((e) => (
            <div key={e.offer.id} className="relative flex flex-col gap-2 border-b border-l border-border p-3">
              <button
                type="button"
                onClick={() => compare.remove(e.offer.id)}
                className="absolute right-2 top-2 z-10 flex size-7 items-center justify-center rounded-full bg-card/90 shadow-sm"
                aria-label={`Usuń ${e.offer.hotel_name} z porównania`}
              >
                <X className="size-4" aria-hidden="true" />
              </button>
              <OfferImage src={e.offer.image_url} alt={e.offer.hotel_name} className="aspect-video w-full rounded-lg" />
              <Link href={`/oferta/${e.offer.id}`} className="font-bold leading-snug hover:underline">
                {e.offer.hotel_name}
              </Link>
              <span className="text-xs text-muted-foreground">
                {placeLabel(e.offer)} · {providerLabel(e.offer.provider)}
              </span>
            </div>
          ))}
          {rows.map((row) => (
            <div key={row.label} className="contents">
              <div className="sticky left-0 z-10 border-b border-border bg-card px-3 py-2.5 text-xs font-semibold text-muted-foreground">{row.label}</div>
              {offers.map((e) => {
                const winnerId = typeof row.best === 'function' ? row.best(offers) : row.best ? best[row.best] : null;
                const winner = winnerId === e.offer.id;
                return (
                  <div key={e.offer.id} className={cn('tabular border-b border-l border-border px-3 py-2.5 text-sm', winner && 'bg-accent font-semibold text-accent-foreground')}>
                    <span className="inline-flex items-center gap-1.5">
                      {winner && <Trophy className="size-3.5" aria-label="najlepsze" />}
                      {row.value(e)}
                    </span>
                  </div>
                );
              })}
            </div>
          ))}
        </div>
      </div>
      {q.data.missing_ids.length > 0 && (
        <p className="text-xs text-muted-foreground">{q.data.missing_ids.length} ofert zniknęło z bazy i zostało pominiętych.</p>
      )}
    </div>
  );
}
