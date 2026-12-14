'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { useMemo, useState } from 'react';
import { Building2, EyeOff, RotateCcw } from 'lucide-react';

import { CalendarGrid, CheapestDates } from '@/components/calendar/CalendarGrid';
import { HotelScoreSection } from '@/components/hotels/HotelScoreSection';
import { OfferImage } from '@/components/offers/OfferImage';
import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { WarningIcons } from '@/components/value/ValueParts';
import { fetchHotel } from '@/lib/api';
import { formatDateRange, formatNights, formatPrice, formatRating, mealLabel, providerLabel } from '@/lib/format';
import { restTime, useBlacklist, useWatchedHotels } from '@/lib/personal';
import { cn } from '@/lib/utils';
import { cardWarnings, useUserPreferences } from '@/lib/value';
import type { OfferResponse } from '@/types/api';

function Stat({ label, value }: { label: string; value: React.ReactNode }) {
  return (
    <div className="rounded-xl border border-border bg-card px-3 py-2.5">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="tabular text-[15px] font-semibold">{value}</div>
    </div>
  );
}

/** Jeden hotel, wszystkie warianty: terminy, długości, lotniska, wyżywienie, biura. */
export function HotelScreen({ name, country }: { name: string; country: string }) {
  const { prefs } = useUserPreferences();
  const [party, setParty] = useState(false);
  const q = useQuery({
    queryKey: ['hotel', name, country, party ? `${prefs.adults}-${prefs.children}` : 'all'],
    queryFn: () => fetchHotel(name, country, party ? { adults: prefs.adults, children: prefs.children } : undefined),
    enabled: Boolean(name && country),
    retry: 0,
  });
  const { watch, unwatch, hotels } = useWatchedHotels();
  const { add } = useBlacklist();
  const [target, setTarget] = useState('');
  const [nights, setNights] = useState<number | null>(null);
  const [airport, setAirport] = useState<string | null>(null);
  const [meal, setMeal] = useState<string | null>(null);
  const [provider, setProvider] = useState<string | null>(null);

  const offers = useMemo(
    () =>
      (q.data?.offers ?? []).filter(
        (o) =>
          (nights === null || o.duration_nights === nights) &&
          (airport === null || (o.departure_airport || o.departure_city) === airport) &&
          (meal === null || o.meal_type === meal) &&
          (provider === null || o.provider === provider),
      ),
    [q.data, nights, airport, meal, provider],
  );

  if (!name || !country) return <p className="text-sm text-muted-foreground">Brak nazwy hotelu w linku.</p>;
  if (q.isPending) return <div className="h-96 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie hotelu" />;
  if (q.isError || !q.data) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-2xl border border-border bg-card p-5 text-sm">
        <p>{q.error?.message ?? 'Nie mamy ofert tego hotelu.'}</p>
        <Button asChild variant="outline" size="sm">
          <Link href="/">Wróć do wyszukiwania</Link>
        </Button>
      </div>
    );
  }

  const h = q.data.hotel;
  const back = new Set(q.data.back_ids);
  const watchedEntry = hotels.find((w) => w.name.trim().toLowerCase() === h.name.trim().toLowerCase() && w.country === h.country);
  const watched = h.watched || Boolean(watchedEntry);
  const cells = q.data.calendar;

  const filterRow = (label: string, values: (string | number)[], current: string | number | null, setter: (v: never) => void, fmt: (v: never) => string) =>
    values.length > 1 && (
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="w-20 text-xs font-semibold text-muted-foreground">{label}</span>
        <Chip className="h-8 text-xs" selected={current === null} onClick={() => setter(null as never)}>
          Wszystkie
        </Chip>
        {values.map((v) => (
          <Chip key={v} className="h-8 text-xs" selected={current === v} onClick={() => setter(v as never)}>
            {fmt(v as never)}
          </Chip>
        ))}
      </div>
    );

  return (
    <div className="flex flex-col gap-6">
      <header className="grid gap-4 lg:grid-cols-[360px_minmax(0,1fr)] lg:gap-8">
        <OfferImage src={h.image_url} alt={h.name} className="h-40 w-full rounded-2xl lg:aspect-video lg:h-auto" />
        <div className="flex flex-col gap-3">
          <div>
            <p className="text-[13px] text-muted-foreground">
              {[h.country, h.region, h.city].filter(Boolean).join(' · ')} · {h.providers.map(providerLabel).join(', ')}
            </p>
            <h1 className="text-2xl font-bold tracking-tight lg:text-3xl">{h.name}</h1>
            <p className="text-sm text-foreground/80">{[h.stars ? `${h.stars}★` : null, formatRating(h.rating) && `ocena gości ${formatRating(h.rating)}`].filter(Boolean).join(' · ')}</p>
          </div>
          <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Stat label="Najtaniej / os." value={h.min_pp !== null ? formatPrice(h.min_pp) : '–'} />
            <Stat label="Mediana / os." value={h.median_pp !== null ? formatPrice(h.median_pp) : '–'} />
            <Stat label="Ofert do kupienia" value={h.available} />
            <Stat label="Wyprzedanych" value={h.unavailable} />
          </div>
          {h.back_in_stock > 0 && (
            <p className="inline-flex items-center gap-1.5 self-start rounded-full bg-primary/10 px-3 py-1 text-xs font-semibold text-primary">
              <RotateCcw className="size-3.5" aria-hidden="true" />
              {h.back_in_stock} {h.back_in_stock === 1 ? 'termin wrócił' : 'terminy wróciły'} do sprzedaży w ostatnich 2 tygodniach
            </p>
          )}
          <div className="flex flex-wrap items-end gap-2">
            {!watched && (
              <label className="flex w-36 flex-col gap-1 text-xs text-muted-foreground">
                Daj znać poniżej (zł/os.)
                <Input type="number" min={0} step={100} value={target} placeholder="opcjonalnie" onChange={(e) => setTarget(e.target.value)} className="h-9" />
              </label>
            )}
            <Button
              variant={watched ? 'secondary' : 'default'}
              size="sm"
              disabled={watch.isPending || unwatch.isPending}
              onClick={() => (watched ? unwatch.mutate({ name: h.name, country: h.country }) : watch.mutate({ name: h.name, country: h.country, target_pp: target ? Number(target) : null }))}
            >
              <Building2 aria-hidden="true" />
              {watched ? `Obserwujesz${watchedEntry?.target_pp ? ` (cel ${formatPrice(watchedEntry.target_pp)})` : ''}` : 'Obserwuj hotel'}
            </Button>
            <Button variant="ghost" size="sm" disabled={h.blacklisted || add.isPending} onClick={() => add.mutate({ kind: 'hotel', value: h.name, country: h.country })}>
              <EyeOff aria-hidden="true" />
              {h.blacklisted ? 'Ukryty w wynikach' : 'Ukryj hotel'}
            </Button>
          </div>
        </div>
      </header>

      <HotelScoreSection name={h.name} country={h.country} />

      <section className="flex flex-col gap-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <h2 className="text-lg font-bold">Kalendarz cen: dzień wylotu × lotnisko</h2>
          <Chip className="h-8 text-xs" selected={party} onClick={() => setParty(!party)}>
            Tylko dla {prefs.adults} dor.{prefs.children ? ` + ${prefs.children} dz.` : ''}
          </Chip>
        </div>
        <CheapestDates cells={cells} />
        <CalendarGrid cells={cells} />
      </section>

      <section className="flex flex-col gap-3">
        <h2 className="text-lg font-bold">Wszystkie warianty ({offers.length})</h2>
        <div className="flex flex-col gap-2">
          {filterRow('Noce', h.nights, nights, setNights as never, (v: number) => formatNights(v))}
          {filterRow('Lotnisko', h.airports, airport, setAirport as never, (v: string) => v)}
          {filterRow('Wyżywienie', h.meals, meal, setMeal as never, (v: string) => mealLabel(v, 'short'))}
          {filterRow('Biuro', h.providers, provider, setProvider as never, (v: string) => providerLabel(v))}
        </div>
        {q.data.offers_truncated && <p className="text-xs text-muted-foreground">Pokazujemy 600 najbliższych terminów; kalendarz i podsumowanie liczą wszystkie.</p>}
        <VariantsTable offers={offers} back={back} />
      </section>
    </div>
  );
}

function VariantsTable({ offers, back }: { offers: OfferResponse[]; back: Set<string> }) {
  const { prefs } = useUserPreferences();
  if (!offers.length) return <p className="text-sm text-muted-foreground">Brak wariantów dla tych filtrów.</p>;
  return (
    <div className="overflow-x-auto rounded-2xl border border-border bg-card">
      <table className="tabular w-full text-sm">
        <thead>
          <tr className="border-b border-border text-left text-xs text-muted-foreground">
            <th className="px-3 py-2 font-semibold">Termin</th>
            <th className="px-3 py-2 font-semibold">Wylot</th>
            <th className="hidden px-3 py-2 font-semibold sm:table-cell">Wyżywienie</th>
            <th className="hidden px-3 py-2 font-semibold md:table-cell">Biuro</th>
            <th className="hidden px-3 py-2 font-semibold lg:table-cell" title="Realny czas w hotelu i koszt godziny wypoczynku">
              Wypoczynek
            </th>
            <th className="px-3 py-2 text-right font-semibold">Cena / os.</th>
          </tr>
        </thead>
        <tbody>
          {offers.map((o) => {
            const rest = restTime(o, prefs.flights);
            const warnings = cardWarnings(o, prefs.home_airports, prefs.flights);
            return (
              <tr key={o.id} className="border-b border-border last:border-0 hover:bg-secondary/60">
                <td className="px-3 py-2">
                  <Link href={`/oferta/${o.id}`} className="font-medium hover:underline">
                    {formatDateRange(o.departure_date, o.return_date)}
                  </Link>
                  <span className="block text-xs text-muted-foreground">{formatNights(o.duration_nights)}</span>
                </td>
                <td className="px-3 py-2">
                  {o.departure_airport || o.departure_city}
                  {o.outbound_time && <span className="block text-xs text-muted-foreground">{o.outbound_time} / powrót {o.return_time ?? '?'}</span>}
                </td>
                <td className="hidden px-3 py-2 sm:table-cell">{mealLabel(o.meal_type, 'short')}</td>
                <td className="hidden px-3 py-2 md:table-cell">{providerLabel(o.provider)}</td>
                <td className="hidden px-3 py-2 lg:table-cell">
                  {rest.days.toLocaleString('pl-PL')} doby · {formatPrice(rest.costPerHour)}/h{rest.estimated && <span className="text-muted-foreground"> *</span>}
                </td>
                <td className="px-3 py-2 text-right">
                  <span className={cn('inline-flex items-center gap-1.5 font-semibold')}>
                    {back.has(o.id) && (
                      <span title="Wróciła do sprzedaży" className="text-primary">
                        <RotateCcw className="size-3.5" aria-label="wróciła" />
                      </span>
                    )}
                    <WarningIcons warnings={warnings} />
                    {formatPrice(o.price_per_person, o.currency)}
                  </span>
                </td>
              </tr>
            );
          })}
        </tbody>
      </table>
      <p className="px-3 py-2 text-[11px] text-muted-foreground">* bez godzin lotów: szacunek dla wylotu i powrotu w południe.</p>
    </div>
  );
}
