'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { ArrowUpRight, ChevronLeft } from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { fetchOfferDetail } from '@/lib/api';
import { compareToSimilar, explainDeal, priceTrend } from '@/lib/dealAnalysis';
import {
  formatAgo,
  formatDateRange,
  formatNights,
  formatPeople,
  formatPrice,
  formatRating,
  mealLabel,
  placeLabel,
  providerLabel,
  providerLocative,
  transportLabel,
} from '@/lib/format';
import { resolveOfferBookingUrl } from '@/lib/urlUtils';
import { cn } from '@/lib/utils';
import { PriceComparisonBar } from './PriceComparisonBar';
import { PriceHistoryChart } from './PriceHistoryChart';
import { useSameHotel, useSimilarOffers } from './useOfferContext';

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-border bg-card px-3 py-2.5">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-[13px] font-semibold">{value}</div>
    </div>
  );
}

export function OfferDetailScreen({ id }: { id: string }) {
  const { data: offer, isPending, isError } = useQuery({ queryKey: ['offer', id], queryFn: () => fetchOfferDetail(id) });
  const similar = useSimilarOffers(offer);
  const sameHotel = useSameHotel(offer);

  if (isPending) return <div className="h-[260px] animate-pulse bg-secondary" aria-label="Ładowanie oferty" />;
  if (isError || !offer) {
    return (
      <div className="px-4 pt-6">
        <p className="font-semibold">Nie znaleziono tej oferty.</p>
        <p className="mt-1 text-sm text-muted-foreground">Mogła zniknąć z oferty biura albo link jest nieaktualny.</p>
        <Button asChild variant="outline" className="mt-4">
          <Link href="/">Wróć do wyszukiwania</Link>
        </Button>
      </div>
    );
  }

  const price = Number(offer.price_per_person);
  const cmp = compareToSimilar(price, similar.others.map((o) => Number(o.price_per_person)));
  const trend = priceTrend(offer.price_history);
  const why = explainDeal(cmp, trend, similar.label);
  const isDeal = cmp ? cmp.diffPct <= -10 : false;
  const bookingUrl = resolveOfferBookingUrl(offer);
  const people = offer.adults + offer.children;
  const meta = [offer.hotel_stars ? `${offer.hotel_stars}★` : null, formatRating(offer.hotel_rating) && `ocena gości ${formatRating(offer.hotel_rating)}`]
    .filter(Boolean)
    .join(' · ');

  return (
    <article className="pb-28">
      <div className="relative">
        <OfferImage src={offer.image_url} alt={offer.hotel_name} className="h-[260px] w-full" />
        <Link href="/" aria-label="Wróć" className="absolute left-3 top-3 flex size-11 items-center justify-center rounded-full bg-card shadow-sm">
          <ChevronLeft className="size-5" aria-hidden="true" />
        </Link>
      </div>

      <div className="mx-auto flex max-w-xl flex-col gap-4 px-4 pt-4">
        <header className="flex flex-col gap-1">
          <p className="text-[13px] text-muted-foreground">
            {placeLabel(offer)} · {providerLabel(offer.provider)}
          </p>
          <h1 className="text-2xl font-bold tracking-tight">{offer.hotel_name}</h1>
          {meta && <p className="text-[13px] text-foreground/80">{meta}</p>}
          {!offer.is_available && <Badge variant="neutral" className="mt-1">Oferta niedostępna u biura</Badge>}
        </header>

        <div className="grid grid-cols-2 gap-2">
          <Fact label="Termin" value={`${formatDateRange(offer.departure_date, offer.return_date)}, ${formatNights(offer.duration_nights)}`} />
          <Fact label="Wylot" value={`${offer.departure_city}, ${transportLabel(offer.transport_type)}`} />
          <Fact label="Wyżywienie" value={mealLabel(offer.meal_type)} />
          <Fact label="Osoby" value={formatPeople(offer.adults, offer.children)} />
        </div>

        <Card className="flex flex-col gap-3 p-4">
          <div className="flex items-start justify-between gap-3">
            <div className="tabular">
              <div className="text-[28px] font-bold tracking-tight">
                {formatPrice(offer.price_per_person, offer.currency)} <span className="text-sm font-medium text-muted-foreground">/ os.</span>
              </div>
              <div className="text-[13px] text-muted-foreground">
                {formatPrice(offer.price_total, offer.currency)} łącznie za {people} os.
              </div>
            </div>
            {isDeal && <Badge variant="deal" className="px-2.5 py-1 text-[13px]">Okazja</Badge>}
          </div>
          <h2 className="text-[15px] font-semibold">{isDeal ? 'Dlaczego to okazja' : 'Jak wypada cena'}</h2>
          {similar.isPending ? (
            <p className="text-sm text-muted-foreground">Porównuję z podobnymi ofertami…</p>
          ) : (
            <p className="text-sm leading-relaxed text-foreground/80">
              {why || 'Za mało podobnych ofert i sprawdzeń ceny, żeby ocenić tę cenę.'}
            </p>
          )}
          {cmp && <PriceComparisonBar price={price} cmp={cmp} />}
        </Card>

        <Card className="flex flex-col gap-2.5 p-4">
          <div className="flex items-baseline justify-between">
            <h2 className="text-[15px] font-semibold">Historia ceny</h2>
            <span className="text-xs text-muted-foreground">od {new Date(offer.first_seen_at).toLocaleDateString('pl-PL')}</span>
          </div>
          <PriceHistoryChart history={offer.price_history} />
        </Card>

        {sameHotel.dates.length > 1 && (
          <section className="flex flex-col gap-2">
            <h2 className="text-[15px] font-semibold">Inne terminy tego hotelu</h2>
            <ul className="overflow-hidden rounded-2xl border border-border bg-card">
              {sameHotel.dates.slice(0, 8).map((o) => {
                const current = o.id === offer.id;
                return (
                  <li key={o.id} className="border-b border-border last:border-0">
                    <Link
                      href={`/oferta/${o.id}`}
                      aria-current={current ? 'page' : undefined}
                      className={cn('tabular flex justify-between px-3.5 py-3 text-sm', current && 'bg-accent font-semibold')}
                    >
                      <span>
                        {formatDateRange(o.departure_date, o.return_date)} · {formatNights(o.duration_nights)}
                        {current && ' (ta)'}
                      </span>
                      <span className="font-semibold">{formatPrice(o.price_per_person, o.currency)}</span>
                    </Link>
                  </li>
                );
              })}
            </ul>
          </section>
        )}

        {similar.others.length > 0 && (
          <section className="flex flex-col gap-2">
            <h2 className="text-[15px] font-semibold">Podobne oferty</h2>
            {[...similar.others]
              .filter((o) => o.hotel_name !== offer.hotel_name)
              .sort((a, b) => Number(a.price_per_person) - Number(b.price_per_person))
              .slice(0, 3)
              .map((o) => (
                <Link key={o.id} href={`/oferta/${o.id}`} className="tabular flex items-center justify-between gap-3 rounded-2xl border border-border bg-card px-3.5 py-3 text-sm">
                  <span className="min-w-0">
                    <span className="block truncate font-semibold">
                      {o.hotel_name} {o.hotel_stars ? `${o.hotel_stars}★` : ''}
                    </span>
                    <span className="block truncate text-xs text-muted-foreground">
                      {formatDateRange(o.departure_date, o.return_date)} · {o.city || o.region || o.country} · {providerLabel(o.provider)}
                    </span>
                  </span>
                  <span className="flex-none font-semibold">{formatPrice(o.price_per_person, o.currency)}</span>
                </Link>
              ))}
          </section>
        )}
      </div>

      <div className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-card pb-[max(1.25rem,env(safe-area-inset-bottom))] pt-3">
        <div className="mx-auto flex max-w-xl items-center gap-3 px-4">
          <div className="tabular flex-1">
            <div className="text-lg font-bold">{formatPrice(offer.price_per_person, offer.currency)} / os.</div>
            <div className="text-xs text-muted-foreground">sprawdzono {formatAgo(offer.last_seen_at)}</div>
          </div>
          {bookingUrl ? (
            <Button asChild size="lg">
              <a href={bookingUrl} target="_blank" rel="noopener noreferrer">
                Otwórz w {providerLocative(offer.provider)}
                <ArrowUpRight aria-hidden="true" />
              </a>
            </Button>
          ) : (
            <Button size="lg" disabled>
              Brak linku do biura
            </Button>
          )}
        </div>
      </div>
    </article>
  );
}
