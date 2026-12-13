'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { AlertTriangle, ArrowDown, Bell, ChevronRight, Luggage, Siren, Sparkles, XCircle } from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { OfferListCard, OfferListCardSkeleton } from '@/components/offers/OfferListCard';
import { formatAgo, formatPrice } from '@/lib/format';
import { fetchToday, type TodayResponse } from '@/lib/today';
import { cn } from '@/lib/utils';
import type { OfferResponse } from '@/types/api';

const shortDate = (iso: string) => new Date(iso).toLocaleDateString('pl-PL', { day: 'numeric', month: 'short' });

function Section({ id, title, icon: Icon, count, children, tone }: {
  id: string;
  title: string;
  icon: typeof Bell;
  count?: number;
  children: React.ReactNode;
  tone?: 'alert';
}) {
  return (
    <section id={id} className="flex scroll-mt-20 flex-col gap-2">
      <h2 className="flex items-center gap-2 text-[15px] font-semibold">
        <Icon className={cn('size-4', tone === 'alert' ? 'text-destructive' : 'text-primary')} aria-hidden="true" />
        {title}
        {count !== undefined && <span className="tabular text-muted-foreground">{count}</span>}
      </h2>
      {children}
    </section>
  );
}

/** Wiersz z małym zdjęciem: hotel, termin i coś po prawej (cena, spadek). */
function OfferRow({ offer, right, sub, tone }: { offer: OfferResponse; right: React.ReactNode; sub?: React.ReactNode; tone?: 'alert' }) {
  return (
    <Link
      href={`/oferta/${offer.id}`}
      className={cn(
        'flex items-center gap-3 rounded-2xl border bg-card p-2.5 hover:bg-secondary',
        tone === 'alert' ? 'border-destructive/40' : 'border-border',
      )}
    >
      <OfferImage src={offer.image_url} alt="" className="size-14 flex-none rounded-xl" />
      <span className="flex min-w-0 flex-1 flex-col">
        <span className="truncate text-[15px] font-semibold">{offer.hotel_name}</span>
        <span className="truncate text-xs text-muted-foreground">
          {offer.country}
          {offer.region ? `, ${offer.region}` : ''} · {shortDate(offer.departure_date)} · {offer.duration_nights} nocy · {offer.departure_city}
        </span>
        {sub && <span className="truncate text-xs">{sub}</span>}
      </span>
      <span className="tabular flex-none text-right text-sm">{right}</span>
    </Link>
  );
}

/** Polska odmiana: 1 błąd, 2-4 błędy, 5+ błędów. */
function plural(n: number, one: string, few: string, many: string) {
  const d = n % 10;
  const t = n % 100;
  if (n === 1) return one;
  return d >= 2 && d <= 4 && (t < 12 || t > 14) ? few : many;
}

function Summary({ d }: { d: TodayResponse }) {
  const chips = [
    { href: '#bledy', label: plural(d.counts.price_errors, 'błąd cenowy', 'błędy cenowe', 'błędów cenowych'), n: d.counts.price_errors, alert: true },
    { href: '#spadki', label: 'potaniało', n: d.counts.watched_drops },
    { href: '#nowe', label: plural(d.counts.new_for_you, 'nowa okazja', 'nowe okazje', 'nowych okazji'), n: d.counts.new_for_you },
    { href: '#alerty', label: plural(d.counts.alerts, 'alert', 'alerty', 'alertów'), n: d.counts.alerts },
  ].filter((c) => c.n > 0);
  if (!chips.length) return null;
  return (
    <div className="flex flex-wrap gap-2">
      {chips.map((c) => (
        <a
          key={c.href}
          href={c.href}
          className={cn(
            'rounded-full border px-3 py-1 text-sm',
            c.alert ? 'border-destructive/40 bg-destructive/10 text-destructive' : 'border-border bg-card hover:bg-secondary',
          )}
        >
          <b className="tabular">{c.n}</b> {c.label}
        </a>
      ))}
    </div>
  );
}

function TripCountdown({ trip }: { trip: TodayResponse['trips'][number] }) {
  const pct = trip.total ? Math.round((trip.done / trip.total) * 100) : 0;
  return (
    <Link href={`/wyjazdy#${trip.offer_id}`} className="flex flex-col gap-2 rounded-2xl border border-border bg-accent p-4 hover:bg-secondary">
      <span className="flex items-center gap-3">
        <Luggage className="size-6 flex-none text-primary" aria-hidden="true" />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="text-lg font-bold leading-tight">{trip.countdown}</span>
          <span className="truncate text-sm text-muted-foreground">
            {trip.hotel_name} · {trip.country}
            {trip.departure_date ? ` · ${shortDate(trip.departure_date)}` : ''}
          </span>
        </span>
        <ChevronRight className="size-4 flex-none text-muted-foreground" aria-hidden="true" />
      </span>
      <span className="flex items-center gap-2 text-xs text-muted-foreground">
        <span className="h-1.5 flex-1 overflow-hidden rounded-full bg-secondary" aria-hidden="true">
          <span className="block h-full rounded-full bg-primary" style={{ width: `${pct}%` }} />
        </span>
        <span className="tabular">przygotowania {trip.done}/{trip.total}</span>
      </span>
      {trip.warnings > 0 && (
        <span className="flex items-center gap-1.5 text-sm font-medium text-destructive">
          <AlertTriangle className="size-4" aria-hidden="true" />
          Sprawdź dokumenty
        </span>
      )}
      {trip.next && !trip.warnings && (
        <span className="text-sm">
          Następne: <b>{trip.next.title}</b>
          <span className="text-muted-foreground"> · do {shortDate(trip.next.due_date)}</span>
        </span>
      )}
    </Link>
  );
}

export function TodayScreen() {
  const q = useQuery({ queryKey: ['today'], queryFn: () => fetchToday(true), staleTime: 60_000 });

  if (q.isError) {
    return (
      <div role="alert" className="rounded-2xl border border-border bg-card p-5 text-sm">
        Nie udało się pobrać zmian. Sprawdź, czy serwer działa.
      </div>
    );
  }
  if (q.isPending) {
    return (
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {Array.from({ length: 3 }, (_, i) => (
          <OfferListCardSkeleton key={i} grid />
        ))}
      </div>
    );
  }
  const d = q.data;
  const nothing =
    !d.price_errors.length && !d.watched_drops.length && !d.new_for_you.length && !d.alerts.length && !d.watched_gone.length;

  return (
    <div className="flex flex-col gap-6">
      <p className="text-sm text-muted-foreground">
        Zmiany od ostatniej wizyty ({formatAgo(d.since)})
        {d.last_import_at ? ` · ostatni import ${formatAgo(d.last_import_at)}` : ''}
      </p>
      <Summary d={d} />

      {d.trips.length > 0 && (
        <div className="grid gap-3 lg:grid-cols-2">
          {d.trips.slice(0, 2).map((t) => (
            <TripCountdown key={t.offer_id} trip={t} />
          ))}
        </div>
      )}

      <div className="flex flex-col gap-6 lg:grid lg:grid-cols-2 lg:items-start lg:gap-8">
        {d.price_errors.length > 0 && (
          <Section id="bledy" title="Błędy cenowe i ultratanie oferty" icon={Siren} count={d.price_errors.length} tone="alert">
            <p className="text-xs text-muted-foreground">
              Cena dużo niższa niż u podobnych ofert. Takie ceny szybko znikają, a biuro może próbować anulować rezerwację z oczywistym błędem: zrób zrzut ekranu.
            </p>
            <ul className="flex flex-col gap-2">
              {d.price_errors.map(({ offer, signal }) => (
                <li key={offer.id}>
                  <OfferRow
                    offer={offer}
                    tone={signal.level === 'error' ? 'alert' : undefined}
                    sub={<span className={signal.level === 'error' ? 'font-semibold text-destructive' : 'font-semibold'}>{signal.label}</span>}
                    right={
                      <>
                        <span className="block font-bold">{formatPrice(offer.price_per_person)}</span>
                        <span className="block text-xs text-muted-foreground line-through">{formatPrice(signal.market_pp)}</span>
                        <span className="block text-xs font-semibold text-primary">−{Math.round(signal.discount_pct)}%</span>
                      </>
                    }
                  />
                </li>
              ))}
            </ul>
          </Section>
        )}

        {d.watched_drops.length > 0 && (
          <Section id="spadki" title="Obserwowane potaniały" icon={ArrowDown} count={d.counts.watched_drops}>
            <ul className="flex flex-col gap-2">
              {d.watched_drops.map((w) => (
                <li key={w.offer.id}>
                  <OfferRow
                    offer={w.offer}
                    right={
                      <>
                        <span className="block font-bold">{formatPrice(w.now_pp)}</span>
                        <span className="block text-xs text-muted-foreground line-through">{formatPrice(w.before_pp)}</span>
                        <span className="block text-xs font-semibold text-primary">−{formatPrice(w.drop_pp)}/os.</span>
                      </>
                    }
                  />
                </li>
              ))}
            </ul>
          </Section>
        )}

        {d.alerts.length > 0 && (
          <Section id="alerty" title="Wysłane alerty" icon={Bell} count={d.counts.alerts}>
            <ul className="flex flex-col gap-2">
              {d.alerts.map((a) =>
                a.offer ? (
                  <li key={a.id}>
                    <OfferRow
                      offer={a.offer}
                      tone={a.alert_type === 'price_error' ? 'alert' : undefined}
                      sub={<span className="text-muted-foreground">{a.message.split(' · ')[0]} · {formatAgo(a.triggered_at)}</span>}
                      right={<span className="font-semibold">{a.current_price ? formatPrice(a.current_price) : ''}</span>}
                    />
                  </li>
                ) : null,
              )}
            </ul>
          </Section>
        )}

        {d.watched_gone.length > 0 && (
          <Section id="zniknely" title="Obserwowane zniknęły" icon={XCircle} count={d.counts.watched_gone}>
            <ul className="flex flex-col gap-2">
              {d.watched_gone.map((g) => (
                <li key={g.offer.id}>
                  <OfferRow offer={g.offer} sub={<span className="text-muted-foreground">plan B jest na stronie oferty</span>} right={<span className="text-xs text-muted-foreground">{formatAgo(g.since)}</span>} />
                </li>
              ))}
            </ul>
          </Section>
        )}
      </div>

      {d.new_for_you.length > 0 && (
        <Section id="nowe" title="Nowe okazje dla Ciebie" icon={Sparkles} count={d.new_for_you.length}>
          <p className="text-xs text-muted-foreground">Nowe albo tańsze od ostatniej wizyty, pasujące do Twojego profilu.</p>
          <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
            {d.new_for_you.map(({ offer, reasons }) => (
              <li key={offer.id}>
                <OfferListCard offer={offer} variant="grid" reasons={reasons} />
              </li>
            ))}
          </ul>
        </Section>
      )}

      {nothing && (
        <div className="rounded-2xl border border-dashed border-input bg-card p-5 text-sm text-muted-foreground">
          Od ostatniej wizyty nic się nie zmieniło: żadnych spadków cen obserwowanych ofert, nowych okazji ani alertów.{' '}
          <Link href="/okazje" className="font-medium text-primary underline-offset-2 hover:underline">
            Zobacz wszystkie okazje
          </Link>{' '}
          albo{' '}
          <Link href="/gdziekolwiek" className="font-medium text-primary underline-offset-2 hover:underline">
            wylosuj wyjazd gdziekolwiek
          </Link>
          .
        </div>
      )}
    </div>
  );
}
