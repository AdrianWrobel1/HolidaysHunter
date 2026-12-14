'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { Building2, CalendarDays, Clock3, Layers, PlaneTakeoff, PiggyBank, Utensils } from 'lucide-react';

import { Card } from '@/components/ui/card';
import { fetchOfferSavings } from '@/lib/api';
import { formatPrice, providerLabel } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { SavingKind, SavingOption, SavingsDay } from '@/types/api';

const ICONS: Record<SavingKind, typeof CalendarDays> = {
  date: CalendarDays,
  airport: PlaneTakeoff,
  agency: Building2,
  board: Utensils,
  upgrade: Utensils,
  nights: Clock3,
  combo: Layers,
};

const dayFmt = new Intl.DateTimeFormat('pl-PL', { weekday: 'short', day: 'numeric', month: 'numeric' });

function signed(n: number): string {
  if (Math.abs(n) < 1) return 'ta sama cena';
  return `${n < 0 ? '−' : '+'}${formatPrice(Math.abs(n))}`;
}

function OptionRow({ option, people }: { option: SavingOption; people: number }) {
  const Icon = ICONS[option.kind];
  const saves = option.saving_per_person > 0;
  return (
    <Link
      href={`/oferta/${option.offer.id}`}
      className="flex items-start gap-3 rounded-2xl border border-border bg-card px-3.5 py-3 text-sm hover:bg-secondary"
    >
      <Icon className={cn('mt-0.5 size-4 flex-none', saves ? 'text-value' : 'text-muted-foreground')} aria-hidden />
      <span className="min-w-0 flex-1">
        <span className="block font-semibold">{option.title}</span>
        <span className="block text-xs leading-relaxed text-muted-foreground">{option.explain}</span>
      </span>
      <span className="tabular flex-none text-right">
        <span className={cn('block font-semibold', saves ? 'text-value' : 'text-foreground')}>
          {saves ? `−${formatPrice(option.saving_per_person)}` : signed(-option.saving_per_person)}
        </span>
        <span className="block text-[11px] text-muted-foreground">
          {people > 1 && saves ? `−${formatPrice(option.saving_total)} razem` : 'na osobę'}
        </span>
      </span>
    </Link>
  );
}

/** Pasek dni: cena tego hotelu przy tych samych warunkach (lotnisko, noce, wyżywienie). */
function DateStrip({ days }: { days: SavingsDay[] }) {
  const cheapest = Math.min(...days.map((d) => d.price_per_person));
  return (
    <section className="flex flex-col gap-2">
      <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">
        Ten sam hotel i warunki, inny dzień wylotu
      </h3>
      <div className="-mx-1 flex gap-1.5 overflow-x-auto px-1 pb-1">
        {days.map((d) => {
          const inner = (
            <>
              <span className="block text-[11px] capitalize text-muted-foreground">{dayFmt.format(new Date(d.date))}</span>
              <span className="tabular block text-[13px] font-semibold">{formatPrice(d.price_per_person)}</span>
              <span
                className={cn(
                  'tabular block text-[11px]',
                  d.is_current ? 'text-muted-foreground' : d.diff_per_person < 0 ? 'text-value' : 'text-muted-foreground',
                )}
              >
                {d.is_current ? 'Twój termin' : signed(d.diff_per_person)}
              </span>
            </>
          );
          const cls = cn(
            'min-w-[84px] flex-none rounded-xl border px-2.5 py-2 text-center',
            d.is_current ? 'border-foreground/40 bg-secondary' : 'border-border bg-card hover:bg-secondary',
            !d.is_current && d.price_per_person === cheapest && 'border-value/60',
          );
          return d.is_current ? (
            <div key={d.date} className={cls} aria-current="true">
              {inner}
            </div>
          ) : (
            <Link key={d.date} href={`/oferta/${d.offer_id}`} className={cls} title={providerLabel(d.provider)}>
              {inner}
            </Link>
          );
        })}
      </div>
    </section>
  );
}

/** „Ile zaoszczędzę, jeśli zmienię warunki?” – tylko prawdziwe oferty tego samego hotelu. */
export function SavingsCard({ offerId, enabled = true }: { offerId: string; enabled?: boolean }) {
  const q = useQuery({ queryKey: ['savings', offerId], queryFn: () => fetchOfferSavings(offerId), enabled });
  if (!enabled) return null;
  if (q.isPending) {
    return <div className="h-24 animate-pulse rounded-2xl border border-border bg-card" aria-label="Szukam tańszych wariantów" />;
  }
  if (!q.data) return null;
  const { summary, options, date_strip, people, window_days, fresh_hours, compared } = q.data;
  const savings = options.filter((o) => o.saving_per_person > 0);
  const extras = options.filter((o) => o.saving_per_person <= 0);

  return (
    <Card className="flex flex-col gap-3 p-4 lg:p-5">
      <div className="flex items-start gap-2.5">
        <PiggyBank className="mt-0.5 size-5 flex-none text-value" aria-hidden />
        <div>
          <h2 className="text-[15px] font-semibold lg:text-base">Ile zaoszczędzę, jeśli zmienię warunki?</h2>
          <p className="text-sm leading-relaxed text-foreground/80">{summary}</p>
        </div>
      </div>

      {date_strip.length > 1 && <DateStrip days={date_strip} />}

      {savings.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Taniej, jeśli zmienisz</h3>
          {savings.map((o) => (
            <OptionRow key={`${o.kind}-${o.offer.id}`} option={o} people={people} />
          ))}
        </section>
      )}

      {extras.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Warto rozważyć</h3>
          {extras.map((o) => (
            <OptionRow key={`${o.kind}-${o.offer.id}`} option={o} people={people} />
          ))}
        </section>
      )}

      {compared > 0 && (
        <p className="text-xs text-muted-foreground">
          Porównujemy tylko prawdziwe oferty tego hotelu dla tego samego składu osób: ±{window_days} dni, inne lotniska,
          długości, wyżywienie i biura, widziane u biura w ostatnich {fresh_hours} godz. Kliknij wariant, żeby zobaczyć
          szczegóły i sprawdzić cenę u biura.
        </p>
      )}
    </Card>
  );
}
