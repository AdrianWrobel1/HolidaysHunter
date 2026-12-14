'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';
import { ArrowUpRight, Check, GitCompareArrows, Heart, Link2 } from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { fetchOfferDetail, fetchWatchlist, unwatchOffer, watchOffer } from '@/lib/api';
import { useCompare } from '@/lib/compare';
import { AddToPlanButton } from '@/components/together/AddToPlanButton';
import { compareToSimilar, explainDeal, priceTrend } from '@/lib/dealAnalysis';
import {
  formatAgo,
  formatDateRange,
  formatNights,
  formatPeople,
  formatPrice,
  formatRating,
  isFamilyPrice,
  mealLabel,
  placeLabel,
  providerLabel,
  providerLocative,
  transportLabel,
} from '@/lib/format';
import { resolveOfferBookingUrl } from '@/lib/urlUtils';
import { cardWarnings, priceAge, useNow, useUserPreferences, type PriceAge } from '@/lib/value';
import { PriceAgeLabel, ProofLine, ValueHero, WarningList } from '@/components/value/ValueParts';
import { cn } from '@/lib/utils';
import type { OfferDetailResponse } from '@/types/api';
import { BackToSearch } from './BackToSearch';
import { HotelPlaceCard } from './HotelPlaceCard';
import { BestTimeCard, DealScoreCard, ReviewsCard, TripCostCard, WeatherCard } from './OfferSections';
import { OfferTripSections } from '@/components/trips/OfferTripSections';
import { HotelActions, RestTimeCard } from './PersonalSections';
import { PriceComparisonBar } from './PriceComparisonBar';
import { PriceTimelineCard } from './PriceTimelineCard';
import { SavingsCard } from './SavingsCard';
import { ConditionChangesCard, PlanBCard, PriceCheckBox } from './TrustSections';
import { useSameHotel, useSimilarOffers } from './useOfferContext';

function Fact({ label, value }: { label: string; value: string }) {
  return (
    <div className="rounded-xl border border-border bg-card px-3 py-2.5">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="text-[13px] font-semibold">{value}</div>
    </div>
  );
}

/** Obserwuj (powiadomienie o spadku ceny), porównaj, kopiuj link. */
function OfferActions({ offer, className }: { offer: OfferDetailResponse; className?: string }) {
  const qc = useQueryClient();
  const compare = useCompare();
  const [copied, setCopied] = useState(false);
  const watchlist = useQuery({ queryKey: ['watchlist'], queryFn: fetchWatchlist });
  const watched = watchlist.data?.some((w) => w.offer.id === offer.id) ?? false;
  const toggleWatch = useMutation({
    mutationFn: async () => {
      if (watched) await unwatchOffer(offer.id);
      else await watchOffer(offer.id);
    },
    onSuccess: () => qc.invalidateQueries({ queryKey: ['watchlist'] }),
  });
  const inCompare = compare.has(offer.id);

  return (
    <div className={cn('grid grid-cols-3 gap-2', className)}>
      <Button
        variant={watched ? 'secondary' : 'outline'}
        size="sm"
        onClick={() => toggleWatch.mutate()}
        disabled={toggleWatch.isPending || watchlist.isPending}
        aria-pressed={watched}
        title="Dostaniesz powiadomienie, gdy cena spadnie"
      >
        <Heart className={cn(watched && 'fill-current text-primary')} aria-hidden="true" />
        {watched ? 'Obserwujesz' : 'Obserwuj'}
      </Button>
      <Button variant={inCompare ? 'secondary' : 'outline'} size="sm" onClick={() => compare.toggle(offer.id)} aria-pressed={inCompare}>
        <GitCompareArrows className={cn(inCompare && 'text-primary')} aria-hidden="true" />
        {inCompare ? 'W porównaniu' : 'Porównaj'}
      </Button>
      <Button
        variant="outline"
        size="sm"
        onClick={async () => {
          await navigator.clipboard?.writeText(window.location.href).catch(() => undefined);
          setCopied(true);
          setTimeout(() => setCopied(false), 2000);
        }}
      >
        {copied ? <Check aria-hidden="true" /> : <Link2 aria-hidden="true" />}
        {copied ? 'Skopiowano' : 'Kopiuj link'}
      </Button>
      <AddToPlanButton offerId={offer.id} hotelName={offer.hotel_name} className="col-span-3" />
      {inCompare && compare.ids.length >= 2 && (
        <Link href="/porownaj" className="col-span-3 text-center text-xs font-semibold text-primary hover:underline">
          Porównaj {compare.ids.length} oferty →
        </Link>
      )}
    </div>
  );
}

/** Duża liczba wartości + cena obok + dowód i wiek ceny. */
function ValueSummary({ offer, age, people }: { offer: OfferDetailResponse; age: PriceAge | null; people: number }) {
  return (
    <div className="flex flex-col gap-1.5">
      <div className="flex items-start justify-between gap-3">
        <ValueHero value={offer.value} age={age} size="lg" />
        <div className="tabular text-right">
          {isFamilyPrice(offer) ? (
            <>
              <div className="text-[26px] font-bold leading-tight tracking-tight">
                {formatPrice(offer.price_total, offer.currency)}
                <span className="text-sm font-medium text-muted-foreground"> za całą rodzinę</span>
              </div>
              <div className="text-[13px] text-muted-foreground">
                Cena biura dla wieku Twoich dzieci · śr. {formatPrice(offer.price_per_person, offer.currency)} / os.
              </div>
            </>
          ) : (
            <>
              <div className="text-[26px] font-bold leading-tight tracking-tight">
                {formatPrice(offer.price_per_person, offer.currency)}
                <span className="text-sm font-medium text-muted-foreground"> / os.</span>
              </div>
              <div className="text-[13px] text-muted-foreground">
                {formatPrice(offer.price_total, offer.currency)} za {people} os.
              </div>
            </>
          )}
        </div>
      </div>
      <ProofLine value={offer.value} className="text-[13px]" />
      <PriceAgeLabel age={age} className="text-xs" />
      {age?.stale && (
        <p className="rounded-lg bg-notice/12 px-3 py-2 text-xs text-notice">
          Ta cena nie była potwierdzona od dłuższego czasu, więc ocena okazji jest zablokowana. Sprawdź aktualną cenę u biura.
        </p>
      )}
    </div>
  );
}

function BookingButton({ offer, className }: { offer: OfferDetailResponse; className?: string }) {
  const bookingUrl = resolveOfferBookingUrl(offer);
  return bookingUrl ? (
    <Button asChild size="lg" className={className}>
      <a href={bookingUrl} target="_blank" rel="noopener noreferrer">
        Otwórz w {providerLocative(offer.provider)}
        <ArrowUpRight aria-hidden="true" />
      </a>
    </Button>
  ) : (
    <Button size="lg" disabled className={className}>
      Brak linku do biura
    </Button>
  );
}

export function OfferDetailScreen({ id }: { id: string }) {
  const { data: offer, isPending, isError } = useQuery({ queryKey: ['offer', id], queryFn: () => fetchOfferDetail(id) });
  const similar = useSimilarOffers(offer);
  const sameHotel = useSameHotel(offer);
  const { prefs: user } = useUserPreferences();
  const now = useNow();

  if (isPending) return <div className="h-[260px] animate-pulse bg-secondary lg:m-8 lg:h-[420px] lg:rounded-3xl" aria-label="Ładowanie oferty" />;
  if (isError || !offer) {
    return (
      <div className="px-4 pt-6 lg:px-8">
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
  const people = offer.adults + offer.children;
  const meta = [offer.hotel_stars ? `${offer.hotel_stars}★` : null, formatRating(offer.hotel_rating) && `ocena gości ${formatRating(offer.hotel_rating)}`]
    .filter(Boolean)
    .join(' · ');
  const nightly = price / Math.max(offer.duration_nights, 1);
  const age = priceAge(offer.last_seen_at, user.max_price_age_hours, now);
  const warnings = cardWarnings(offer, user.home_airports, user.flights);

  return (
    <article className="pb-28 lg:px-8 lg:pb-12 lg:pt-6">
      <div className="relative mx-auto lg:max-w-[1400px]">
        <OfferImage src={offer.image_url} alt={offer.hotel_name} className="h-[260px] w-full lg:h-[340px] lg:rounded-3xl" />
        <BackToSearch />
      </div>

      <div className="mx-auto flex max-w-xl flex-col gap-4 px-4 pt-4 lg:grid lg:max-w-[1400px] lg:grid-cols-[minmax(0,1fr)_380px] lg:items-start lg:gap-8 lg:px-0 lg:pt-6">
        {/* Lewa kolumna: wszystko o ofercie */}
        <div className="flex min-w-0 flex-col gap-4 lg:gap-5">
          <header className="flex flex-col gap-1">
            <p className="text-[13px] text-muted-foreground">
              {placeLabel(offer)} · {providerLabel(offer.provider)}
            </p>
            <h1 className="text-2xl font-bold tracking-tight lg:text-4xl">{offer.hotel_name}</h1>
            {meta && <p className="text-[13px] text-foreground/80 lg:text-sm">{meta}</p>}
            {!offer.is_available && <Badge variant="neutral" className="mt-1">Oferta niedostępna u biura</Badge>}
            <HotelActions offer={offer} className="mt-2" />
          </header>

          <div className="grid grid-cols-2 gap-2 sm:grid-cols-3 xl:grid-cols-6">
            <Fact label="Termin" value={formatDateRange(offer.departure_date, offer.return_date)} />
            <Fact label="Długość" value={formatNights(offer.duration_nights)} />
            <Fact label="Wylot" value={`${offer.departure_city}, ${transportLabel(offer.transport_type)}`} />
            <Fact label="Wyżywienie" value={mealLabel(offer.meal_type)} />
            <Fact label="Osoby" value={formatPeople(offer.adults, offer.children, offer.child_ages)} />
            <Fact label="Za noc / os." value={formatPrice(nightly, offer.currency)} />
          </div>

          {/* Telefon: cena i akcje zaraz pod faktami */}
          <Card className="flex flex-col gap-3 p-4 lg:hidden">
            <ValueSummary offer={offer} age={age} people={people} />
            <PriceCheckBox offer={offer} />
            <WarningList warnings={warnings} />
            <OfferActions offer={offer} />
          </Card>

          <PlanBCard offerId={offer.id} enabled={!offer.is_available} />

          <SavingsCard offerId={offer.id} enabled={offer.is_available} />

          <ConditionChangesCard offerId={offer.id} />

          <PriceTimelineCard offer={offer} age={age} threshold={user.min_value_pct} />

          <DealScoreCard offer={offer} />

          <Card className="flex flex-col gap-3 p-4 lg:p-5">
            <h2 className="text-[15px] font-semibold lg:text-base">Na tle podobnych ofert</h2>
            {similar.isPending ? (
              <p className="text-sm text-muted-foreground">Porównuję z podobnymi ofertami…</p>
            ) : (
              <p className="text-sm leading-relaxed text-foreground/80">{why || 'Za mało podobnych ofert i sprawdzeń ceny, żeby ocenić tę cenę.'}</p>
            )}
            {cmp && <PriceComparisonBar price={price} cmp={cmp} />}
          </Card>

          <HotelPlaceCard offer={offer} />

          <div className="grid gap-4 lg:gap-5 xl:grid-cols-2">
            <WeatherCard offer={offer} />
            <BestTimeCard offer={offer} />
          </div>

          <div className="grid gap-4 lg:gap-5 xl:grid-cols-2">
            <TripCostCard offer={offer} />
            <RestTimeCard offer={offer} />
          </div>

          <ReviewsCard offer={offer} />

          <OfferTripSections offer={offer} />


          <div className="grid gap-4 lg:gap-5 xl:grid-cols-2">
            {sameHotel.dates.length > 1 && (
              <section className="flex flex-col gap-2">
                <h2 className="text-[15px] font-semibold">Inne terminy tego hotelu</h2>
                <ul className="overflow-hidden rounded-2xl border border-border bg-card">
                  {sameHotel.dates.slice(0, 12).map((o) => {
                    const current = o.id === offer.id;
                    return (
                      <li key={o.id} className="border-b border-border last:border-0">
                        <Link
                          href={`/oferta/${o.id}`}
                          aria-current={current ? 'page' : undefined}
                          className={cn('tabular flex justify-between gap-3 px-3.5 py-3 text-sm hover:bg-secondary', current && 'bg-accent font-semibold')}
                        >
                          <span>
                            {formatDateRange(o.departure_date, o.return_date)} · {formatNights(o.duration_nights)} · {o.departure_city}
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
                <h2 className="text-[15px] font-semibold">Podobne oferty, taniej</h2>
                {[...similar.others]
                  .filter((o) => o.hotel_name !== offer.hotel_name)
                  .sort((a, b) => Number(a.price_per_person) - Number(b.price_per_person))
                  .slice(0, 5)
                  .map((o) => (
                    <Link
                      key={o.id}
                      href={`/oferta/${o.id}`}
                      className="tabular flex items-center justify-between gap-3 rounded-2xl border border-border bg-card px-3.5 py-3 text-sm hover:bg-secondary"
                    >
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
        </div>

        {/* Prawa kolumna (komputer): cena, rezerwacja i akcje zawsze na widoku */}
        <aside className="sticky top-6 hidden flex-col gap-4 lg:flex">
          <Card className="flex flex-col gap-4 p-5">
            <ValueSummary offer={offer} age={age} people={people} />
            <PriceCheckBox offer={offer} />
            <WarningList warnings={warnings} />
            <dl className="grid grid-cols-2 gap-x-3 gap-y-1.5 text-sm">
              <dt className="text-muted-foreground">Termin</dt>
              <dd className="text-right font-medium">{formatDateRange(offer.departure_date, offer.return_date)}</dd>
              <dt className="text-muted-foreground">Noce</dt>
              <dd className="text-right font-medium">{offer.duration_nights}</dd>
              <dt className="text-muted-foreground">Wylot z</dt>
              <dd className="truncate text-right font-medium">{offer.departure_city}</dd>
              <dt className="text-muted-foreground">Biuro</dt>
              <dd className="text-right font-medium">{providerLabel(offer.provider)}</dd>
              <dt className="text-muted-foreground">Sprawdzono</dt>
              <dd className={cn('text-right font-medium', age?.stale && 'text-notice')}>{formatAgo(offer.last_seen_at)}</dd>
              <dt className="text-muted-foreground">W bazie od</dt>
              <dd className="text-right font-medium">{offer.days_available} dni</dd>
            </dl>
            <BookingButton offer={offer} className="w-full" />
            <OfferActions offer={offer} />
          </Card>
        </aside>
      </div>

      {/* Telefon: dolny pasek z ceną i przyciskiem do biura */}
      <div className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-card pb-[max(1.25rem,env(safe-area-inset-bottom))] pt-3 lg:hidden">
        <div className="mx-auto flex max-w-xl items-center gap-3 px-4">
          <div className="tabular flex-1">
            <div className="text-lg font-bold">{formatPrice(offer.price_per_person, offer.currency)} / os.</div>
            <PriceAgeLabel age={age} />
          </div>
          <BookingButton offer={offer} />
        </div>
      </div>
    </article>
  );
}
