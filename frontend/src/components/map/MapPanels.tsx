'use client';

import { useQuery } from '@tanstack/react-query';
import { ArrowLeft, ExternalLink, Flame, MapPin, Plane, Search, Star, X } from 'lucide-react';
import Link from 'next/link';

import { OfferImage } from '@/components/offers/OfferImage';
import { Chip } from '@/components/ui/chip';
import { fetchMapRegion } from '@/lib/api';
import {
  compactPrice,
  DEAL_LEGEND,
  dealSwatch,
  regionApiParams,
  monthLabel,
  NIGHTS,
  priceBreaks,
  priceLegend,
  searchHref,
  upcomingMonths,
  type MapCountry,
  type MapFilters,
  type MapFlight,
  type MapMode,
  type MapRegion,
  type MapStats,
  type NightsPreset,
} from '@/lib/dealMap';
import { formatDateRange, formatPrice, mealLabel, providerLabel } from '@/lib/format';
import { cn } from '@/lib/utils';

const addDays = (iso: string, n: number) => {
  const [y, m, d] = iso.split('-').map(Number);
  const dt = new Date(y, m - 1, d + n);
  return `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, '0')}-${String(dt.getDate()).padStart(2, '0')}`;
};

// --- tryb kolorów -------------------------------------------------------------------------------

export function ModeToggle({ mode, onChange, className }: { mode: MapMode; onChange: (m: MapMode) => void; className?: string }) {
  const opts: { value: MapMode; label: string; icon: React.ReactNode }[] = [
    { value: 'okazja', label: 'Okazje', icon: <Flame className="size-4" aria-hidden="true" /> },
    { value: 'cena', label: 'Ceny', icon: <span aria-hidden="true">zł</span> },
  ];
  return (
    <div role="radiogroup" aria-label="Koloruj mapę według" className={cn('grid grid-cols-2 gap-1 rounded-full bg-secondary p-1', className)}>
      {opts.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={mode === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            'inline-flex h-8 items-center justify-center gap-1.5 rounded-full px-3 text-[13px] font-semibold text-muted-foreground transition-colors',
            mode === o.value && 'bg-card text-foreground shadow-sm',
          )}
        >
          {o.icon}
          {o.label}
        </button>
      ))}
    </div>
  );
}

// --- filtry ---------------------------------------------------------------------------------

export function MonthChips({ value, onChange, className }: { value: string; onChange: (v: string) => void; className?: string }) {
  const months = upcomingMonths();
  return (
    <div className={cn('flex gap-1.5 overflow-x-auto pb-1 [scrollbar-width:none]', className)}>
      <Chip selected={!value} onClick={() => onChange('')}>
        Dowolnie
      </Chip>
      <Chip selected={value === 'lm'} onClick={() => onChange('lm')}>
        <Flame className="size-3.5 text-orange-500" aria-hidden="true" />
        Last minute
      </Chip>
      {months.map((m, i) => (
        <Chip key={m.value} selected={value === m.value} onClick={() => onChange(value === m.value ? '' : m.value)} title={m.long}>
          {m.label}
          {(i === 0 || m.label.startsWith('sty')) && <span className="text-[11px] opacity-60">{String(m.year).slice(2)}</span>}
        </Chip>
      ))}
    </div>
  );
}

const BUDGETS = [2000, 3000, 4000, 5000, 7000];
const PARTIES = ['2+0', '1+0', '2+1', '2+2', '3+0', '4+0'];

function partyText(p: string) {
  const [a, c] = p.split('+').map(Number);
  const adults = a === 1 ? '1 dorosły' : `${a} dorosłych`;
  return c ? `${adults} + ${c} ${c === 1 ? 'dziecko' : 'dzieci'}` : adults;
}

export function FilterControls({
  filters,
  set,
  airports,
  partyLabel,
}: {
  filters: MapFilters;
  set: (patch: Partial<MapFilters>) => void;
  airports: string[];
  partyLabel: string | null;
}) {
  return (
    <div className="flex flex-col gap-4">
      <section>
        <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Budżet za osobę</h3>
        <div className="flex flex-wrap gap-1.5">
          <Chip selected={!filters.budget} onClick={() => set({ budget: undefined })}>
            Bez limitu
          </Chip>
          {BUDGETS.map((b) => (
            <Chip key={b} selected={filters.budget === b} onClick={() => set({ budget: filters.budget === b ? undefined : b })}>
              do {compactPrice(b)}
            </Chip>
          ))}
        </div>
      </section>
      <section>
        <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Ile nocy</h3>
        <div className="flex flex-wrap gap-1.5">
          <Chip selected={!filters.nights} onClick={() => set({ nights: '' })}>
            Dowolnie
          </Chip>
          {(Object.keys(NIGHTS) as Exclude<NightsPreset, ''>[]).map((k) => (
            <Chip key={k} selected={filters.nights === k} onClick={() => set({ nights: filters.nights === k ? '' : k })}>
              {NIGHTS[k].label}
            </Chip>
          ))}
        </div>
      </section>
      <section>
        <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Kto jedzie</h3>
        <div className="flex flex-wrap gap-1.5">
          <Chip selected={filters.party === 'mine'} onClick={() => set({ party: 'mine' })}>
            Mój profil{partyLabel ? ` (${partyLabel})` : ''}
          </Chip>
          {PARTIES.map((p) => (
            <Chip key={p} selected={filters.party === p} onClick={() => set({ party: p })} title={partyText(p)}>
              {p.endsWith('+0') ? `${p[0]} os.` : p}
            </Chip>
          ))}
        </div>
        {filters.party !== 'mine' && filters.party.split('+')[1] !== '0' && (
          <p className="mt-1.5 text-xs text-muted-foreground">
            Ceny rodzinne są dokładne tylko dla „Mój profil” (wiek dzieci z profilu).
          </p>
        )}
      </section>
      {airports.length > 0 && (
        <section>
          <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Wylot z</h3>
          <div className="flex flex-wrap gap-1.5">
            <Chip selected={!filters.airports.length} onClick={() => set({ airports: [] })}>
              Wszystkie
            </Chip>
            {airports.map((a) => {
              const on = filters.airports.includes(a);
              return (
                <Chip
                  key={a}
                  selected={on}
                  onClick={() => set({ airports: on ? filters.airports.filter((x) => x !== a) : [...filters.airports, a] })}
                >
                  {a}
                </Chip>
              );
            })}
          </div>
        </section>
      )}
      <section>
        <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Standard</h3>
        <div className="flex flex-wrap gap-1.5">
          <Chip selected={filters.allInclusive} onClick={() => set({ allInclusive: !filters.allInclusive })}>
            All inclusive
          </Chip>
          <Chip selected={filters.stars4} onClick={() => set({ stars4: !filters.stars4 })}>
            <Star className="size-3.5" aria-hidden="true" /> 4+
          </Chip>
          <Chip selected={filters.rating8} onClick={() => set({ rating8: !filters.rating8 })}>
            Ocena 8+
          </Chip>
        </div>
      </section>
      <section>
        <h3 className="mb-1.5 text-xs font-semibold uppercase tracking-wide text-muted-foreground">Na mapie</h3>
        <Chip selected={filters.flights} onClick={() => set({ flights: !filters.flights })}>
          <Plane className="size-3.5" aria-hidden="true" /> Same loty (Aviasales)
        </Chip>
      </section>
    </div>
  );
}

/** Ile filtrów odbiega od domyślnych (licznik na przycisku „Filtry”). */
export function activeFilterCount(f: MapFilters): number {
  return [f.budget, f.nights, f.airports.length, f.allInclusive, f.stars4, f.rating8, f.flights, f.party !== 'mine'].filter(Boolean)
    .length;
}

// --- legenda --------------------------------------------------------------------------------

export function Legend({ mode, prices, className }: { mode: MapMode; prices: number[]; className?: string }) {
  const items =
    mode === 'cena'
      ? priceLegend(priceBreaks(prices)).map((i) => ({ color: i.swatch.bg, text: i.text }))
      : DEAL_LEGEND.slice(0, 5).map((s) => ({ color: s.bg, text: s.label }));
  return (
    <div className={cn('rounded-xl border border-border bg-card/95 px-3 py-2 text-[11px] shadow-sm backdrop-blur', className)}>
      <p className="mb-1 font-semibold text-foreground">{mode === 'cena' ? 'Najniższa cena za osobę' : 'Najlepsza okazja w miejscu'}</p>
      <ul className="flex flex-col gap-0.5">
        {items.map((i) => (
          <li key={i.text} className="flex items-center gap-1.5 text-muted-foreground">
            <span className="size-2.5 shrink-0 rounded-full" style={{ background: i.color }} />
            {i.text}
          </li>
        ))}
      </ul>
    </div>
  );
}

// --- ranking kierunków -----------------------------------------------------------------------

export type Place = ({ kind: 'country' } & MapCountry) | ({ kind: 'region' } & MapRegion);

export const placeKey = (p: Place) => (p.kind === 'country' ? `c:${p.name}` : `r:${p.id}`);

function ScoreBadge({ score, discount }: { score: number | null; discount?: number | null }) {
  const s = dealSwatch(score);
  if (score === null) return <span className="text-[11px] text-muted-foreground">za mało danych</span>;
  return (
    <span className="inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-[11px] font-bold tabular" style={{ background: s.bg, color: s.fg }}>
      {score >= 80 && <Flame className="size-3" aria-hidden="true" />}
      {discount !== null && discount !== undefined && discount >= 1 ? `−${Math.round(discount)}%` : score}
    </span>
  );
}

function StatsLine({ s }: { s: MapStats }) {
  return (
    <span className="text-xs text-muted-foreground">
      {s.hotels} {s.hotels === 1 ? 'hotel' : s.hotels < 5 ? 'hotele' : 'hoteli'} · {s.offers} {s.offers === 1 ? 'termin' : 'terminów'}
      {s.deals > 0 && (
        <>
          {' · '}
          <span className="font-semibold text-value">{s.deals} okazji</span>
        </>
      )}
    </span>
  );
}

export function PlaceRow({
  place,
  rank,
  active,
  onSelect,
  onHover,
}: {
  place: Place;
  rank: number;
  active: boolean;
  onSelect: () => void;
  onHover: (on: boolean) => void;
}) {
  const discount = place.best?.discount_pct ?? place.best_discount_pct;
  return (
    <li>
      <button
        type="button"
        onClick={onSelect}
        onMouseEnter={() => onHover(true)}
        onMouseLeave={() => onHover(false)}
        onFocus={() => onHover(true)}
        onBlur={() => onHover(false)}
        className={cn(
          'flex w-full items-center gap-3 rounded-xl px-2.5 py-2 text-left transition-colors hover:bg-secondary',
          active && 'bg-secondary',
        )}
      >
        <span className="w-5 shrink-0 text-center text-xs font-semibold tabular text-muted-foreground">{rank}</span>
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="truncate text-sm font-semibold">
            {place.name}
            {place.kind === 'region' && <span className="font-normal text-muted-foreground"> · {place.country}</span>}
          </span>
          <StatsLine s={place} />
        </span>
        <span className="flex shrink-0 flex-col items-end gap-0.5">
          <span className="text-sm font-bold tabular">od {formatPrice(place.min_pp)}</span>
          <ScoreBadge score={place.best_score} discount={discount} />
        </span>
      </button>
    </li>
  );
}

// --- szczegóły miejsca ------------------------------------------------------------------------

function MonthBars({
  months,
  current,
  onPick,
}: {
  months: { month: string; min_pp: number; offers: number }[];
  current: string;
  onPick: (m: string) => void;
}) {
  if (months.length < 2) return null;
  const max = Math.max(...months.map((m) => m.min_pp));
  const min = Math.min(...months.map((m) => m.min_pp));
  return (
    <section>
      <h3 className="mb-2 text-sm font-semibold">Kiedy najtaniej</h3>
      <div className="flex items-end gap-1">
        {months.map((m) => {
          const h = 14 + (58 * (m.min_pp - min)) / (max - min || 1);
          const cheapest = m.min_pp === min;
          const on = current === m.month;
          return (
            <button
              key={m.month}
              type="button"
              onClick={() => onPick(on ? '' : m.month)}
              title={`${monthLabel(m.month, 'long')}: od ${formatPrice(m.min_pp)} (${m.offers} terminów)`}
              aria-pressed={on}
              className="group flex min-w-0 flex-1 flex-col items-center gap-1"
            >
              <span className="text-[10px] font-semibold tabular text-muted-foreground group-hover:text-foreground">
                {compactPrice(m.min_pp).replace(' tys.', 'k')}
              </span>
              <span
                className={cn(
                  'w-full max-w-9 rounded-t-md transition-colors',
                  cheapest ? 'bg-value' : 'bg-muted-foreground/35 group-hover:bg-muted-foreground/60',
                  on && 'ring-2 ring-foreground ring-offset-1 ring-offset-card',
                )}
                style={{ height: h }}
              />
              <span className={cn('text-[11px]', on ? 'font-bold' : 'text-muted-foreground')}>{monthLabel(m.month)}</span>
            </button>
          );
        })}
      </div>
      <p className="mt-1.5 text-[11px] text-muted-foreground">Najniższa cena za osobę w miesiącu wylotu. Stuknij miesiąc, żeby go wybrać.</p>
    </section>
  );
}

export function RegionDetail({
  region,
  filters,
  set,
  onBack,
}: {
  region: MapRegion;
  filters: MapFilters;
  set: (patch: Partial<MapFilters>) => void;
  onBack: () => void;
}) {
  const params = regionApiParams(filters, region);
  const q = useQuery({ queryKey: ['map-region', params.toString()], queryFn: () => fetchMapRegion(params) });
  const d = q.data;
  // po zmianie filtrów miejsce może nie mieć już żadnej oferty – nie pokazuj starych cen
  const empty = !!d && !d.summary;
  const s = d?.summary ?? region;
  const discount = s.best?.discount_pct ?? s.best_discount_pct;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-start gap-2">
        <button
          type="button"
          onClick={onBack}
          aria-label="Wróć do listy"
          className="-ml-1 flex size-9 shrink-0 items-center justify-center rounded-full hover:bg-secondary"
        >
          <ArrowLeft className="size-5" aria-hidden="true" />
        </button>
        <div className="min-w-0 flex-1">
          <h2 className="truncate text-xl font-bold leading-tight">{region.name}</h2>
          <p className="flex items-center gap-1 text-sm text-muted-foreground">
            <MapPin className="size-3.5" aria-hidden="true" />
            {region.country}
            {region.approx && ' · położenie przybliżone'}
          </p>
        </div>
      </div>

      {empty && (
        <div className="rounded-xl bg-secondary p-4 text-sm">
          <p className="font-semibold">Brak ofert w tym miejscu dla obecnych filtrów.</p>
          <p className="mt-1 text-muted-foreground">Zmień termin, budżet albo skład, albo wróć do listy.</p>
        </div>
      )}
      {!empty && (
      <div className="grid grid-cols-2 gap-2">
        <div className="rounded-xl bg-secondary p-3">
          <p className="text-xs text-muted-foreground">Najtaniej</p>
          <p className="text-2xl font-bold tabular">{formatPrice(s.min_pp)}</p>
          <p className="text-xs text-muted-foreground">za osobę · zwykle {formatPrice(s.median_pp)}</p>
        </div>
        <div className="rounded-xl p-3" style={{ background: dealSwatch(s.best_score).bg, color: dealSwatch(s.best_score).fg }}>
          <p className="text-xs opacity-80">Najlepsza okazja</p>
          <p className="text-2xl font-bold tabular">
            {discount !== null && discount !== undefined && discount >= 1 ? `−${Math.round(discount)}%` : (s.best_score ?? '–')}
          </p>
          <p className="text-xs opacity-80">
            {s.best_score === null ? 'za mało danych do oceny' : discount && discount >= 1 ? 'taniej niż podobne oferty' : `ocena ${s.best_score}/100`}
          </p>
        </div>
      </div>
      )}
      {!empty && <StatsLine s={s} />}

      {d && (
        <MonthBars months={d.months} current={filters.when} onPick={(m) => set({ when: m })} />
      )}

      {d && d.airports.length > 1 && (
        <section>
          <h3 className="mb-2 text-sm font-semibold">Skąd najtaniej</h3>
          <div className="flex flex-wrap gap-1.5">
            {d.airports.slice(0, 8).map((a, i) => (
              <Chip
                key={a.airport}
                selected={filters.airports.length === 1 && filters.airports[0] === a.airport}
                onClick={() => set({ airports: [a.airport] })}
              >
                {i === 0 && <span className="size-2 rounded-full bg-value" aria-hidden="true" />}
                {a.airport} <span className="font-bold tabular">{compactPrice(a.min_pp)}</span>
              </Chip>
            ))}
          </div>
        </section>
      )}

      <section>
        <div className="mb-2 flex items-baseline justify-between gap-2">
          <h3 className="text-sm font-semibold">Hotele{d ? ` (${d.hotels_total})` : ''}</h3>
          <span className="text-xs text-muted-foreground">najlepsza okazja w każdym</span>
        </div>
        {q.isLoading && (
          <ul className="flex flex-col gap-2">
            {[0, 1, 2].map((i) => (
              <li key={i} className="h-20 animate-pulse rounded-xl bg-secondary" />
            ))}
          </ul>
        )}
        {q.isError && <p className="text-sm text-destructive">Nie udało się pobrać hoteli. {(q.error as Error).message}</p>}
        {d && (
          <ul className="flex flex-col gap-2">
            {d.hotels.map((h) => (
              <li key={h.id}>
                <Link
                  href={`/oferta/${h.id}`}
                  className="flex gap-3 rounded-xl border border-border bg-card p-2 transition-colors hover:border-foreground/30 hover:bg-secondary/50"
                >
                  <OfferImage src={h.image_url} alt="" className="size-20 shrink-0 rounded-lg" />
                  <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span className="flex items-start justify-between gap-2">
                      <span className="line-clamp-2 text-sm font-semibold leading-snug">{h.hotel_name}</span>
                      <ScoreBadge score={h.deal_score} discount={h.discount_pct} />
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {h.hotel_stars ? `${'★'.repeat(Math.round(h.hotel_stars))} ` : ''}
                      {h.hotel_rating ? `${h.hotel_rating.toFixed(1)}/10 · ` : ''}
                      {mealLabel(h.meal_type, 'short')} · {providerLabel(h.provider)}
                    </span>
                    <span className="text-xs text-muted-foreground">
                      {formatDateRange(h.departure_date, addDays(h.departure_date, h.nights))} · {h.nights} nocy · z {h.departure_airport}
                    </span>
                    {(h.beach_m !== null || h.transfer_min !== null) && (
                      <span className="text-xs text-muted-foreground">
                        {h.beach_m !== null && `🏖 ${h.beach_m < 1000 ? `${h.beach_m} m` : `${(h.beach_m / 1000).toFixed(1).replace('.', ',')} km`} do plaży`}
                        {h.beach_m !== null && h.transfer_min !== null && ' · '}
                        {h.transfer_min !== null && `🚐 transfer ${h.transfer_min} min`}
                      </span>
                    )}
                    <span className="mt-auto flex items-baseline justify-between gap-2">
                      <span className="text-[11px] text-muted-foreground">
                        {h.variants > 1 ? `${h.variants} terminów, od ${formatPrice(h.min_pp)}` : ''}
                      </span>
                      <span className="text-base font-bold tabular">{formatPrice(h.price_pp)}</span>
                    </span>
                  </span>
                </Link>
              </li>
            ))}
          </ul>
        )}
      </section>

      <Link
        href={searchHref(filters, region.country, region.names)}
        className="inline-flex h-11 items-center justify-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground hover:bg-primary/90"
      >
        <Search className="size-4" aria-hidden="true" />
        Wszystkie oferty: {region.name}
      </Link>
    </div>
  );
}

// --- lot ------------------------------------------------------------------------------------

export function FlightCard({ flight, onClose }: { flight: MapFlight; onClose: () => void }) {
  return (
    <div className="flex flex-col gap-3">
      <div className="flex items-start gap-2">
        <div className="min-w-0 flex-1">
          <p className="flex items-center gap-1.5 text-xs font-semibold uppercase tracking-wide text-sky-600 dark:text-sky-400">
            <Plane className="size-3.5" aria-hidden="true" /> Sam lot, bez hotelu
          </p>
          <h2 className="text-xl font-bold leading-tight">
            {flight.origin_name} → {flight.destination_name}
          </h2>
          {flight.country && <p className="text-sm text-muted-foreground">{flight.country}</p>}
        </div>
        <button type="button" onClick={onClose} aria-label="Zamknij" className="flex size-9 items-center justify-center rounded-full hover:bg-secondary">
          <X className="size-5" aria-hidden="true" />
        </button>
      </div>
      <div className="rounded-xl bg-secondary p-3">
        <p className="text-2xl font-bold tabular">{formatPrice(flight.price)}</p>
        <p className="text-xs text-muted-foreground">
          tam i z powrotem, 1 dorosły · {flight.return_date ? formatDateRange(flight.depart_date, flight.return_date) : flight.depart_date} ·{' '}
          {flight.transfers ? `${flight.transfers} przesiadka` : 'bez przesiadek'}
        </p>
      </div>
      <p className="text-xs text-muted-foreground">Cena z wyszukiwań Aviasales z ostatnich dni – przed zakupem sprawdź aktualną.</p>
      {flight.booking_url && (
        <a
          href={flight.booking_url}
          target="_blank"
          rel="noopener noreferrer"
          className="inline-flex h-11 items-center justify-center gap-2 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground hover:bg-primary/90"
        >
          Sprawdź lot <ExternalLink className="size-4" aria-hidden="true" />
        </a>
      )}
      <Link href="/loty" className="text-center text-sm font-semibold text-primary hover:underline">
        Więcej w zakładce Loty
      </Link>
    </div>
  );
}
