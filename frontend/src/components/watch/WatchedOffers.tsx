'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { HeartOff } from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { Button } from '@/components/ui/button';
import { fetchWatchlist, unwatchOffer } from '@/lib/api';
import { formatDateRange, formatNights, formatPrice, placeLabel, providerLabel } from '@/lib/format';
import { cn } from '@/lib/utils';

/** Pojedyncze oferty obserwowane sercem: cena wtedy i teraz, powiadomienie przy spadku. */
export function WatchedOffers() {
  const qc = useQueryClient();
  const list = useQuery({ queryKey: ['watchlist'], queryFn: fetchWatchlist });
  const remove = useMutation({ mutationFn: unwatchOffer, onSuccess: () => qc.invalidateQueries({ queryKey: ['watchlist'] }) });

  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-[15px] font-semibold">Obserwowane oferty</h2>
      {list.isPending ? (
        <div className="h-24 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />
      ) : list.isError ? (
        <p role="alert" className="rounded-2xl border border-border bg-card p-4 text-sm text-muted-foreground">
          Nie udało się pobrać obserwowanych ofert.
        </p>
      ) : list.data.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-input bg-card p-4 text-sm text-muted-foreground">
          Kliknij „Obserwuj” na stronie oferty. Gdy cena spadnie, dostaniesz powiadomienie na Telegramie.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {list.data.map(({ offer, watched_price_per_person, price_change_pct }) => {
            const down = price_change_pct !== null && price_change_pct < 0;
            const up = price_change_pct !== null && price_change_pct > 0;
            return (
              <li key={offer.id} className="flex items-center gap-3 rounded-2xl border border-border bg-card p-2.5 pr-1.5">
                <OfferImage src={offer.image_url} alt={offer.hotel_name} className="size-16 flex-none rounded-[10px]" />
                <Link href={`/oferta/${offer.id}`} className="flex min-w-0 flex-1 flex-col gap-0.5">
                  <span className="truncate text-[15px] font-semibold">{offer.hotel_name}</span>
                  <span className="truncate text-xs text-muted-foreground">
                    {placeLabel(offer)} · {formatDateRange(offer.departure_date, offer.return_date)} · {formatNights(offer.duration_nights)} ·{' '}
                    {providerLabel(offer.provider)}
                  </span>
                  <span className="tabular text-[13px]">
                    <b>{formatPrice(offer.price_per_person)}</b>/os.
                    {watched_price_per_person && (
                      <span className={cn('ml-1.5 text-xs', down ? 'font-semibold text-deal-foreground' : up ? 'text-notice' : 'text-muted-foreground')}>
                        {down || up ? `${up ? '+' : ''}${price_change_pct}% ` : ''}od {formatPrice(watched_price_per_person)}
                      </span>
                    )}
                    {!offer.is_available && <span className="ml-1.5 text-xs text-notice">zniknęła · zobacz plan B →</span>}
                    {offer.is_available && offer.price_check_status === 'confirmed' && (
                      <span className="ml-1.5 text-xs text-value">✓ potwierdzona</span>
                    )}
                    {offer.is_available && offer.price_check_status === 'changed' && (
                      <span className="ml-1.5 text-xs text-notice">zmiana u biura</span>
                    )}
                  </span>
                </Link>
                <Button
                  variant="ghost"
                  size="icon"
                  aria-label="Przestań obserwować"
                  className="text-muted-foreground"
                  onClick={() => remove.mutate(offer.id)}
                  disabled={remove.isPending}
                >
                  <HeartOff className="size-5" />
                </Button>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
