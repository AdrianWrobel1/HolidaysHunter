'use client';

import Link from 'next/link';
import { BellRing, Building2, RotateCcw, X } from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { Button } from '@/components/ui/button';
import { formatDateRange, formatNights, formatPrice } from '@/lib/format';
import { hotelHref, useWatchedHotels } from '@/lib/personal';

/** Obserwowane hotele: najtańszy termin teraz, cel cenowy, powrót do sprzedaży. */
export function WatchedHotels() {
  const { hotels, query, unwatch } = useWatchedHotels();
  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-[15px] font-semibold">Obserwowane hotele</h2>
      {query.isPending ? (
        <div className="h-24 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />
      ) : query.isError ? (
        <p role="alert" className="rounded-2xl border border-border bg-card p-4 text-sm text-muted-foreground">
          Nie udało się pobrać obserwowanych hoteli.
        </p>
      ) : hotels.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-input bg-card p-4 text-sm text-muted-foreground">
          Kliknij „Obserwuj hotel” na stronie oferty albo hotelu. Zobaczysz tu jego najtańszy termin i to, że wyprzedany hotel wrócił do sprzedaży.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {hotels.map((h) => (
            <li key={`${h.name}-${h.country}`} className="flex items-center gap-3 rounded-2xl border border-border bg-card p-2.5 pr-1.5">
              {h.cheapest ? (
                <OfferImage src={h.cheapest.image_url} alt={h.name} className="size-16 flex-none rounded-[10px]" />
              ) : (
                <div className="flex size-16 flex-none items-center justify-center rounded-[10px] bg-secondary">
                  <Building2 className="size-6 text-muted-foreground" aria-hidden="true" />
                </div>
              )}
              <Link href={hotelHref({ hotel_name: h.name, country: h.country })} className="flex min-w-0 flex-1 flex-col gap-0.5">
                <span className="truncate text-[15px] font-semibold">{h.name}</span>
                <span className="truncate text-xs text-muted-foreground">
                  {h.country} · {h.sold_out ? 'wyprzedany' : `${h.available} ofert`}
                  {h.cheapest && ` · najtaniej ${formatDateRange(h.cheapest.departure_date, h.cheapest.return_date)}, ${formatNights(h.cheapest.duration_nights)}`}
                </span>
                <span className="tabular flex flex-wrap items-center gap-x-2 text-[13px]">
                  {h.cheapest && (
                    <span>
                      od <b>{formatPrice(h.cheapest.price_per_person)}</b>/os.
                    </span>
                  )}
                  {h.target_pp && (
                    <span className={h.below_target ? 'inline-flex items-center gap-1 text-xs font-semibold text-value' : 'text-xs text-muted-foreground'}>
                      {h.below_target && <BellRing className="size-3.5" aria-hidden="true" />}
                      cel {formatPrice(h.target_pp)}
                    </span>
                  )}
                  {h.back_in_stock && (
                    <span className="inline-flex items-center gap-1 text-xs font-semibold text-primary">
                      <RotateCcw className="size-3.5" aria-hidden="true" />
                      wrócił do sprzedaży
                    </span>
                  )}
                </span>
              </Link>
              <Button
                variant="ghost"
                size="icon"
                aria-label={`Przestań obserwować ${h.name}`}
                className="text-muted-foreground"
                disabled={unwatch.isPending}
                onClick={() => unwatch.mutate({ name: h.name, country: h.country })}
              >
                <X aria-hidden="true" />
              </Button>
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
