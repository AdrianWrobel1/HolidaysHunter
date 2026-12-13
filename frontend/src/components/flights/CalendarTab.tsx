'use client';

import { useQuery } from '@tanstack/react-query';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useState } from 'react';
import { ChevronLeft, ChevronRight } from 'lucide-react';

import { FlightCard } from './FlightCard';
import { AirportChips, PlacePicker, Toggle } from './controls';

import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { type FlightFare, dealTone, fetchCalendar, fetchRouteHistory, monthLabel, shiftMonth, zl } from '@/lib/flights';
import { cn } from '@/lib/utils';

const WEEKDAYS = ['pn', 'wt', 'śr', 'cz', 'pt', 'sb', 'nd'];
const TRIPS = [
  { v: '', label: 'W jedną stronę' },
  { v: '3', label: 'Weekend (2–4 dni)' },
  { v: '7', label: 'Tydzień (5–9)' },
  { v: '14', label: '2 tygodnie (12–16)' },
];
const RANGE: Record<string, [number, number]> = { '3': [2, 4], '7': [5, 9], '14': [12, 16] };

const CELL: Record<ReturnType<typeof dealTone>, string> = {
  great: 'border-value bg-value/15',
  good: 'border-deal-foreground/40 bg-deal',
  normal: 'border-border bg-card',
  bad: 'border-border bg-card text-muted-foreground',
  none: 'border-border bg-card',
};

/** Kalendarz cen trasy: najtańszy lot każdego dnia miesiąca + wykres ceny w czasie. */
export function CalendarTab({ onWatch }: { onWatch: (f: FlightFare) => void }) {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const now = new Date();
  const origin = sp.get('z') || 'WAW';
  const dest = sp.get('do');
  const [destLabel, setDestLabel] = useState<string | null>(null);
  const month = sp.get('miesiac') || `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
  const tripRaw = sp.get('powrot') || '';
  const trip = tripRaw && !RANGE[tripRaw] ? (Number(tripRaw) <= 4 ? '3' : Number(tripRaw) <= 9 ? '7' : '14') : tripRaw;
  const oneWay = !trip;
  const [direct, setDirect] = useState(false);
  const [picked, setPicked] = useState<string | null>(null);

  const set = (patch: Record<string, string | undefined>) => {
    const next = new URLSearchParams(sp.toString());
    Object.entries(patch).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
    setPicked(null);
  };

  const cal = useQuery({
    queryKey: ['flight-calendar', origin, dest, month, trip, direct],
    queryFn: () =>
      fetchCalendar({ origin, destination: dest!, month, one_way: oneWay, min_days: RANGE[trip]?.[0], max_days: RANGE[trip]?.[1], direct }),
    enabled: !!dest,
    staleTime: 5 * 60_000,
  });
  const hist = useQuery({
    queryKey: ['flight-route', origin, dest, oneWay, month],
    queryFn: () => fetchRouteHistory(origin, dest!, oneWay, month),
    enabled: !!dest,
  });

  const thisMonth = `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
  const days = cal.data?.days ?? [];
  const lead = days.length ? (new Date(`${days[0].date}T12:00:00`).getDay() + 6) % 7 : 0;
  const selected = days.find((d) => d.date === picked)?.fare ?? null;

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
        <div>
          <p className="mb-1.5 text-sm font-semibold">Skąd</p>
          <AirportChips value={[origin]} onChange={(v) => set({ z: v[0] })} single />
        </div>
        <div className="max-w-md">
          <p className="mb-1.5 text-sm font-semibold">Dokąd</p>
          <PlacePicker
            value={dest}
            label={destLabel ?? cal.data?.destination_name}
            onSelect={(p) => {
              setDestLabel(p.name);
              set({ do: p.code });
            }}
            onClear={() => set({ do: undefined })}
          />
        </div>
        <div className="flex flex-wrap gap-1.5">
          {TRIPS.map((t) => (
            <Chip key={t.v} selected={trip === t.v} onClick={() => set({ powrot: t.v || undefined })}>
              {t.label}
            </Chip>
          ))}
        </div>
        <Toggle label="Tylko bez przesiadek" checked={direct} onChange={setDirect} />
      </div>

      {!dest && <p className="text-sm text-muted-foreground">Wybierz kierunek, a pokażę najtańszy lot na każdy dzień miesiąca i jak cena zmieniała się w czasie.</p>}

      {dest && (
        <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
          <div className="flex items-center justify-between gap-2">
            <Button size="icon" variant="ghost" aria-label="Poprzedni miesiąc" disabled={month <= thisMonth} onClick={() => set({ miesiac: shiftMonth(month, -1) })}>
              <ChevronLeft />
            </Button>
            <div className="text-center">
              <p className="font-bold capitalize">{monthLabel(month)}</p>
              {cal.data && cal.data.min_price !== null && (
                <p className="text-xs text-muted-foreground">
                  od {zl(cal.data.min_price)} · typowo {zl(cal.data.median_price ?? 0)} · ceny na {cal.data.days_with_price} dni
                </p>
              )}
            </div>
            <Button size="icon" variant="ghost" aria-label="Następny miesiąc" onClick={() => set({ miesiac: shiftMonth(month, 1) })}>
              <ChevronRight />
            </Button>
          </div>
          {cal.isError && <p className="text-sm text-destructive">{(cal.error as Error).message}</p>}
          <div className="grid grid-cols-7 gap-1 text-center text-[11px] text-muted-foreground">
            {WEEKDAYS.map((w) => (
              <span key={w}>{w}</span>
            ))}
          </div>
          <div className={cn('grid grid-cols-7 gap-1', cal.isFetching && 'opacity-50')}>
            {Array.from({ length: lead }, (_, i) => (
              <span key={`e${i}`} />
            ))}
            {days.map((d) => {
              const f = d.fare;
              const past = d.date < new Date().toISOString().slice(0, 10);
              return (
                <button
                  key={d.date}
                  type="button"
                  disabled={!f}
                  onClick={() => setPicked(d.date)}
                  className={cn(
                    'flex aspect-square flex-col items-center justify-center rounded-lg border p-0.5 text-xs transition-colors disabled:cursor-default sm:aspect-auto sm:h-16',
                    f ? CELL[dealTone(f.deal)] : 'border-transparent text-muted-foreground/60',
                    d.cheapest && 'ring-2 ring-primary',
                    picked === d.date && 'outline outline-2 outline-foreground',
                    past && 'opacity-40',
                  )}
                  aria-label={f ? `${d.date}: ${zl(f.price)}` : `${d.date}: brak ceny`}
                >
                  <span className="text-[11px]">{Number(d.date.slice(8))}</span>
                  {f && <span className="text-[11px] font-semibold tabular-nums sm:text-sm">{Math.round(f.price)}</span>}
                </button>
              );
            })}
          </div>
          <p className="text-[11px] text-muted-foreground">Zielone: taniej niż zwykle. Obwódka: najtaniej w miesiącu. Puste dni: nikt jeszcze nie szukał tego terminu w Aviasales.</p>
        </div>
      )}

      {selected && <FlightCard fare={selected} onWatch={onWatch} />}

      {dest && hist.data && hist.data.points.length > 1 && (
        <div className="flex flex-col gap-2 rounded-2xl border border-border bg-card p-4">
          <p className="text-sm font-semibold">Najniższa cena w kolejnych dniach (wyloty w tym miesiącu)</p>
          <PriceLine points={hist.data.points} median={hist.data.median_price} />
          <p className="text-xs text-muted-foreground">
            {hist.data.observations} zapisanych cen · najniżej {zl(hist.data.min_price ?? 0)} · mediana {zl(hist.data.median_price ?? 0)}
          </p>
        </div>
      )}
    </div>
  );
}

function PriceLine({ points, median }: { points: { date: string; min_price: number }[]; median: number | null }) {
  const W = 600;
  const H = 140;
  const P = 8;
  const prices = points.map((p) => p.min_price);
  const lo = Math.min(...prices, median ?? Infinity);
  const hi = Math.max(...prices, median ?? -Infinity);
  const span = hi - lo || 1;
  const x = (i: number) => P + (i / (points.length - 1)) * (W - 2 * P);
  const y = (v: number) => H - P - ((v - lo) / span) * (H - 2 * P);
  const d = points.map((p, i) => `${i ? 'L' : 'M'}${x(i).toFixed(1)},${y(p.min_price).toFixed(1)}`).join(' ');
  return (
    <svg viewBox={`0 0 ${W} ${H}`} className="h-36 w-full" role="img" aria-label="Wykres ceny w czasie">
      {median !== null && <line x1={P} x2={W - P} y1={y(median)} y2={y(median)} className="stroke-muted-foreground" strokeDasharray="4 4" strokeWidth={1} />}
      <path d={d} fill="none" className="stroke-primary" strokeWidth={2.5} strokeLinejoin="round" />
      {points.map((p, i) => (
        <circle key={p.date} cx={x(i)} cy={y(p.min_price)} r={3} className="fill-primary">
          <title>{`${p.date}: ${zl(p.min_price)}`}</title>
        </circle>
      ))}
    </svg>
  );
}
