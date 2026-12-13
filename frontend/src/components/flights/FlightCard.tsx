'use client';

import { AlertTriangle, ArrowRight, BellPlus, CalendarDays, ExternalLink, Plane, TrendingDown } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { type FlightDeal, type FlightFare, dealTone, duration, flightDate, flightTime, priceAge, zl } from '@/lib/flights';
import { cn } from '@/lib/utils';

const TONE: Record<ReturnType<typeof dealTone>, string> = {
  great: 'bg-value text-white',
  good: 'bg-deal text-deal-foreground',
  normal: 'bg-secondary text-secondary-foreground',
  bad: 'bg-secondary text-muted-foreground',
  none: 'bg-secondary text-muted-foreground',
};

export function DealBadge({ deal, className }: { deal: FlightDeal | null; className?: string }) {
  if (!deal) return null;
  return (
    <span
      className={cn('inline-flex items-center gap-1 rounded-full px-2.5 py-0.5 text-xs font-semibold', TONE[dealTone(deal)], className)}
      title={deal.reasons.join('\n')}
    >
      {deal.discount_pct !== null && deal.discount_pct >= 5 && <TrendingDown className="size-3.5" aria-hidden="true" />}
      {deal.label}
      {deal.discount_pct !== null && deal.discount_pct >= 5 && ` −${Math.round(deal.discount_pct)}%`}
    </span>
  );
}

export function FlightCard({
  fare,
  onCalendar,
  onWatch,
}: {
  fare: FlightFare;
  onCalendar?: (f: FlightFare) => void;
  onWatch?: (f: FlightFare) => void;
}) {
  const d = fare.deal;
  const out = flightTime(fare.departure_at);
  const back = flightTime(fare.return_at);
  const stops = Math.max(fare.transfers, fare.return_transfers ?? 0);
  const age = priceAge(fare.found_on);
  return (
    <article className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <Plane className="size-3.5" aria-hidden="true" />
            {fare.origin_name.split(' (')[0]}
            {fare.origin_airport && fare.origin_airport !== fare.origin ? ` (${fare.origin_airport})` : ''}
          </p>
          <h3 className="truncate text-lg font-bold leading-tight">
            {fare.destination_name}
            {fare.country && <span className="font-normal text-muted-foreground"> · {fare.country}</span>}
          </h3>
        </div>
        <div className="text-right">
          <p className="text-xl font-bold tabular-nums">{zl(fare.price)}</p>
          <p className="text-[11px] text-muted-foreground">{fare.return_date ? 'tam i z powrotem' : 'w jedną stronę'}, 1 os.</p>
        </div>
      </div>

      <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
        <span className="font-medium">{flightDate(fare.depart_date)}</span>
        {out && <span className="text-muted-foreground">{out}</span>}
        {fare.return_date && (
          <>
            <ArrowRight className="size-3.5 text-muted-foreground" aria-hidden="true" />
            <span className="font-medium">{flightDate(fare.return_date)}</span>
            {back && <span className="text-muted-foreground">{back}</span>}
            <span className="text-muted-foreground">· {fare.trip_days} dni</span>
          </>
        )}
      </div>

      <div className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
        <DealBadge deal={d} />
        {d?.typical_price && <span>zwykle ok. {zl(d.typical_price)}</span>}
        {d?.is_lowest && <span className="font-semibold text-value">najniższa widziana</span>}
        {fare.airline && <span>{fare.airline}</span>}
        {fare.gate && <span>sprzedaje {fare.gate}</span>}
        <span>{stops === 0 ? 'bez przesiadek' : stops === 1 ? '1 przesiadka' : `${stops} przesiadki`}</span>
        {duration(fare.duration_minutes) && <span>{duration(fare.duration_minutes)}</span>}
      </div>

      {d && d.warnings.length > 0 && (
        <ul className="flex flex-col gap-1">
          {d.warnings.map((w) => (
            <li key={w.code} className="flex items-center gap-1.5 text-xs font-medium text-notice">
              <AlertTriangle className="size-3.5 shrink-0" aria-hidden="true" />
              {w.label}
            </li>
          ))}
        </ul>
      )}
      {d && d.score !== null && d.confidence === 'niska' && (
        <p className="text-[11px] text-muted-foreground">Ocena na podstawie {d.sample_size} cen, pewność niska.</p>
      )}

      <div className="mt-auto flex flex-wrap items-center gap-2">
        {fare.booking_url && (
          <Button asChild size="sm">
            <a href={fare.booking_url} target="_blank" rel="noopener noreferrer sponsored">
              Sprawdź i kup
              <ExternalLink aria-hidden="true" />
            </a>
          </Button>
        )}
        {onCalendar && (
          <Button size="sm" variant="outline" onClick={() => onCalendar(fare)}>
            <CalendarDays aria-hidden="true" />
            Kalendarz cen
          </Button>
        )}
        {onWatch && (
          <Button size="sm" variant="ghost" onClick={() => onWatch(fare)}>
            <BellPlus aria-hidden="true" />
            Alert
          </Button>
        )}
        {age && (
          <span className={cn('ml-auto text-[11px]', age.stale ? 'font-medium text-notice' : 'text-muted-foreground')} title="Dzień, w którym ktoś widział tę cenę w Aviasales">
            {age.label}
          </span>
        )}
      </div>
    </article>
  );
}

export function FlightCardSkeleton() {
  return <div className="h-48 animate-pulse rounded-2xl border border-border bg-card" aria-hidden="true" />;
}

export function Grid({ children }: { children: React.ReactNode }) {
  return <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">{children}</div>;
}
