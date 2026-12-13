'use client';

import Link from 'next/link';
import { EyeOff, GitCompareArrows, RotateCcw } from 'lucide-react';

import { useCompare } from '@/lib/compare';
import {
  formatDateRange,
  formatNights,
  formatPeople,
  formatPrice,
  formatRating,
  isFamilyPrice,
  mealLabel,
  placeLabel,
  providerLabel,
} from '@/lib/format';
import { beachText, TAG_BY_CODE, transferText } from '@/lib/hotelInfo';
import { useBackInStock, useBlacklist } from '@/lib/personal';
import { usePrefs } from '@/lib/prefs';
import { cardWarnings, useUserPreferences } from '@/lib/value';
import { cn } from '@/lib/utils';
import type { OfferResponse } from '@/types/api';
import { PriceAgeLabel, ProofLine, useOfferAge, ValueHero, WarningIcons } from '@/components/value/ValueParts';
import { OfferImage } from './OfferImage';

interface Props {
  offer: OfferResponse;
  /** featured = duża karta na telefonie, compact = wiersz listy, grid = kafelek w siatce (komputer) */
  variant?: 'featured' | 'compact' | 'grid';
  /** Dodatkowe powody (np. z radaru last minute) pod ceną. */
  reasons?: string[];
}

function PriceBlock({ offer, size }: { offer: OfferResponse; size: 'lg' | 'md' }) {
  const [prefs] = usePrefs();
  const people = offer.adults + offer.children;
  if (isFamilyPrice(offer)) {
    // Cena dla rodziny: liczy się kwota za wszystkich, „za osobę” to tylko średnia.
    return (
      <div className="tabular flex-none text-right leading-tight">
        <span className={size === 'lg' ? 'text-[22px] font-bold' : 'text-lg font-bold'}>{formatPrice(offer.price_total, offer.currency)}</span>
        <span className="text-xs text-muted-foreground"> za całą rodzinę</span>
        <div className="text-[11px] text-muted-foreground" title="Biuro policzyło cenę dla wieku Twoich dzieci">
          {formatPeople(offer.adults, offer.children, offer.child_ages)} · śr. {formatPrice(offer.price_per_person, offer.currency)} / os.
        </div>
      </div>
    );
  }
  const total = prefs.priceMode === 'total';
  const main = total ? offer.price_total : offer.price_per_person;
  return (
    <div className="tabular flex-none text-right leading-tight">
      <span className={size === 'lg' ? 'text-[22px] font-bold' : 'text-lg font-bold'}>{formatPrice(main, offer.currency)}</span>
      <span className="text-xs text-muted-foreground"> {total ? `za ${people} os.` : '/ os.'}</span>
      <div className="text-[11px] text-muted-foreground">
        {total
          ? `${formatPrice(offer.price_per_person, offer.currency)} / os.`
          : `${formatPrice(offer.price_total, offer.currency)} za ${people} os.`}
      </div>
    </div>
  );
}

function CompareButton({ id, className }: { id: string; className?: string }) {
  const compare = useCompare();
  const on = compare.has(id);
  return (
    <button
      type="button"
      onClick={() => compare.toggle(id)}
      aria-pressed={on}
      title={on ? 'Usuń z porównania' : compare.full ? 'Porównujesz już 4 oferty (najstarsza wypadnie)' : 'Dodaj do porównania'}
      className={cn(
        'flex size-8 items-center justify-center rounded-full border border-border bg-card/95 text-muted-foreground shadow-sm transition-colors hover:text-foreground',
        on && 'border-primary bg-primary text-primary-foreground hover:text-primary-foreground',
        className,
      )}
    >
      <GitCompareArrows className="size-4" aria-hidden="true" />
      <span className="sr-only">{on ? 'Usuń z porównania' : 'Dodaj do porównania'}</span>
    </button>
  );
}

function BackBadge({ className }: { className?: string }) {
  return (
    <span
      title="Oferta była wyprzedana, a teraz znów można ją kupić"
      className={cn('inline-flex items-center gap-1 rounded-full bg-primary px-2 py-0.5 text-[11px] font-semibold text-primary-foreground shadow-sm', className)}
    >
      <RotateCcw className="size-3" aria-hidden="true" />
      Wróciła
    </span>
  );
}

/** Ukryj hotel z wyników (czarna lista; cofniesz w Profilu). */
function HideButton({ offer, className }: { offer: OfferResponse; className?: string }) {
  const { add } = useBlacklist();
  return (
    <button
      type="button"
      onClick={() => add.mutate({ kind: 'hotel', value: offer.hotel_name, country: offer.country })}
      disabled={add.isPending}
      title="Ukryj ten hotel (cofniesz w Profilu → Czarna lista)"
      className={cn(
        'flex size-8 items-center justify-center rounded-full border border-border bg-card/95 text-muted-foreground shadow-sm transition-colors hover:text-foreground',
        className,
      )}
    >
      <EyeOff className="size-4" aria-hidden="true" />
      <span className="sr-only">Ukryj ten hotel</span>
    </button>
  );
}

/** Plaża / transfer / udogodnienia dla dzieci w jednej linii (tylko to, co wiemy). */
function HotelFacts({ offer, max = 3 }: { offer: OfferResponse; max?: number }) {
  const beach = beachText(offer.beach_m) ?? (offer.hotel_tags?.includes('przy_plazy') ? 'przy plaży (wg biura)' : null);
  const transfer = transferText(offer.transfer_min);
  const kids = (offer.hotel_tags ?? []).filter((t) => TAG_BY_CODE[t]?.kids).slice(0, max);
  if (!beach && !transfer && !kids.length) return null;
  return (
    <p className="flex flex-wrap gap-x-2 gap-y-0.5 text-xs text-foreground/80">
      {beach && <span>🏖️ {beach}</span>}
      {transfer && <span>🚌 {transfer}</span>}
      {kids.map((t) => (
        <span key={t}>
          {TAG_BY_CODE[t].icon} {TAG_BY_CODE[t].short}
        </span>
      ))}
    </p>
  );
}

export function OfferListCard({ offer, variant = 'compact', reasons }: Props) {
  const { prefs: user } = useUserPreferences();
  const age = useOfferAge(offer, user.max_price_age_hours);
  const warnings = cardWarnings(offer, user.home_airports, user.flights);
  const back = useBackInStock()[offer.id];
  const rating = formatRating(offer.hotel_rating);
  const stars = offer.hotel_stars ? `${offer.hotel_stars}★` : null;
  const href = `/oferta/${offer.id}`;
  const airport = offer.departure_airport || offer.departure_city;
  const reason = reasons?.find((r) => !r.startsWith('Taniej o'));

  if (variant === 'featured' || variant === 'grid') {
    const grid = variant === 'grid';
    return (
      <div className="group relative h-full">
      <Link
        href={href}
        className="flex h-full flex-col overflow-hidden rounded-2xl border border-border bg-card transition-shadow hover:shadow-md"
      >
        <div className="relative">
          <OfferImage src={offer.image_url} alt={offer.hotel_name} className={cn('w-full', grid ? 'aspect-[16/9]' : 'aspect-video')} />
          {back && <BackBadge className="absolute bottom-2 left-2" />}
        </div>
        <div className="flex flex-1 flex-col gap-1.5 px-3.5 pb-3 pt-3">
          {/* 1. wartość (zawsze tu i w tym kolorze), obok cena */}
          <div className="flex items-start justify-between gap-3">
            <ValueHero value={offer.value} age={age} size={grid ? 'md' : 'lg'} />
            <PriceBlock offer={offer} size={grid ? 'md' : 'lg'} />
          </div>
          <ProofLine value={offer.value} />
          {/* 2. reszta: drugorzędna */}
          <h3 className={cn('mt-1 font-semibold leading-snug', grid ? 'line-clamp-2 text-[14px]' : 'text-[15px]')}>
            {offer.hotel_name}{' '}
            <span className="text-xs font-medium text-muted-foreground">{[stars, rating].filter(Boolean).join(' · ')}</span>
          </h3>
          <p className="truncate text-xs text-muted-foreground">
            {placeLabel(offer)} · {providerLabel(offer.provider)}
          </p>
          <p className="text-xs text-foreground/80">
            {formatDateRange(offer.departure_date, offer.return_date)} · {formatNights(offer.duration_nights)} · z {airport} ·{' '}
            {mealLabel(offer.meal_type, 'short')}
          </p>
          <HotelFacts offer={offer} />
          {reason && <p className="truncate text-xs font-medium text-value">{reason}</p>}
          <div className="mt-auto flex items-center justify-between gap-2 pt-1.5">
            <PriceAgeLabel age={age} />
            <WarningIcons warnings={warnings} />
          </div>
        </div>
      </Link>
      <CompareButton
        id={offer.id}
        className="absolute right-2.5 top-2.5 lg:opacity-0 lg:focus-visible:opacity-100 lg:group-hover:opacity-100 lg:aria-pressed:opacity-100"
      />
      <HideButton offer={offer} className="absolute right-12 top-2.5 lg:opacity-0 lg:focus-visible:opacity-100 lg:group-hover:opacity-100" />
      </div>
    );
  }

  return (
    <Link href={href} className="flex gap-3 rounded-2xl border border-border bg-card p-2.5 transition-shadow hover:shadow-md">
      <div className="relative flex-none">
        <OfferImage src={offer.image_url} alt={offer.hotel_name} className="h-32 w-24 rounded-[10px] lg:h-36 lg:w-44" />
        {back && <BackBadge className="absolute bottom-1.5 left-1.5" />}
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <div className="flex items-start justify-between gap-2">
          <ValueHero value={offer.value} age={age} size="sm" />
          <PriceBlock offer={offer} size="md" />
        </div>
        <ProofLine value={offer.value} />
        <h3 className="mt-0.5 line-clamp-1 text-[14px] font-semibold leading-snug">
          {offer.hotel_name}{' '}
          {(stars || rating) && <span className="text-xs font-medium text-muted-foreground">{[stars, rating].filter(Boolean).join(' · ')}</span>}
        </h3>
        <p className="truncate text-xs text-muted-foreground">
          {placeLabel(offer)} · {providerLabel(offer.provider)}
        </p>
        <p className="truncate text-xs text-foreground/80">
          {formatDateRange(offer.departure_date, offer.return_date)} · {formatNights(offer.duration_nights)} · z {airport} ·{' '}
          {mealLabel(offer.meal_type, 'short')}
        </p>
        <HotelFacts offer={offer} max={2} />
        <div className="mt-auto flex items-center justify-between gap-2 pt-1">
          <PriceAgeLabel age={age} />
          <WarningIcons warnings={warnings} />
        </div>
      </div>
    </Link>
  );
}

export function OfferListCardSkeleton({ featured = false, grid = false }: { featured?: boolean; grid?: boolean }) {
  return (
    <div
      aria-hidden="true"
      className={cn('animate-pulse rounded-2xl border border-border bg-card', grid ? 'h-[330px]' : featured ? 'h-[340px]' : 'h-[134px]')}
    />
  );
}
