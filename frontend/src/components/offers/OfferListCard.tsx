'use client';

import Link from 'next/link';
import { GitCompareArrows } from 'lucide-react';

import { DEAL_TONE_CLASS, dealBadge } from '@/lib/deal';
import { useCompare } from '@/lib/compare';
import {
  formatDateRange,
  formatNights,
  formatPrice,
  formatRating,
  mealLabel,
  placeLabel,
  providerLabel,
} from '@/lib/format';
import { usePrefs } from '@/lib/prefs';
import { cn } from '@/lib/utils';
import type { OfferResponse } from '@/types/api';
import { OfferImage } from './OfferImage';

/** Krótki powód, dla którego oferta jest okazją (gdy mamy na to dane). */
export interface DealHint {
  badge: string;
  reason?: string;
}

interface Props {
  offer: OfferResponse;
  /** featured = duża karta na telefonie, compact = wiersz listy, grid = kafelek w siatce (komputer) */
  variant?: 'featured' | 'compact' | 'grid';
  deal?: DealHint | null;
  /** Dodatkowe powody (np. z radaru last minute) pod ceną. */
  reasons?: string[];
}

function PriceBlock({ offer, size }: { offer: OfferResponse; size: 'lg' | 'md' }) {
  const [prefs] = usePrefs();
  const people = offer.adults + offer.children;
  const total = prefs.priceMode === 'total';
  const main = total ? offer.price_total : offer.price_per_person;
  return (
    <div className="tabular leading-tight">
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

export function OfferListCard({ offer, variant = 'compact', deal, reasons }: Props) {
  const [prefs] = usePrefs();
  const rating = formatRating(offer.hotel_rating);
  const stars = offer.hotel_stars ? `${offer.hotel_stars}★` : null;
  const href = `/oferta/${offer.id}`;
  const auto = prefs.showDealBadges ? dealBadge(offer) : null;
  const badge = deal ? { label: deal.badge, reason: deal.reason, tone: 'great' as const } : auto && auto.tone !== 'typical' ? auto : null;
  const reason = reasons?.[0] ?? badge?.reason;

  if (variant === 'featured' || variant === 'grid') {
    const grid = variant === 'grid';
    return (
      <div className="group relative h-full">
      <Link
        href={href}
        className="flex h-full flex-col overflow-hidden rounded-2xl border border-border bg-card transition-shadow hover:shadow-md"
      >
        <div className="relative">
          <OfferImage src={offer.image_url} alt={offer.hotel_name} className={cn('w-full', grid ? 'aspect-[16/10]' : 'aspect-video')} />
          {badge && (
            <span className={cn('absolute left-2.5 top-2.5 rounded-md px-2 py-0.5 text-xs font-bold shadow-sm', DEAL_TONE_CLASS[badge.tone])}>
              {badge.label}
              {'score' in badge && ` · ${badge.score}`}
            </span>
          )}
        </div>
        <div className="flex flex-1 flex-col gap-1.5 px-3.5 pb-3.5 pt-3">
          <div className="flex justify-between gap-2 text-xs text-muted-foreground">
            <span className="truncate">{placeLabel(offer)}</span>
            <span className="flex-none font-semibold">{providerLabel(offer.provider)}</span>
          </div>
          <h3 className={cn('font-bold leading-snug tracking-tight', grid ? 'line-clamp-2 text-[15px]' : 'text-[17px]')}>
            {offer.hotel_name}{' '}
            <span className="text-[13px] font-medium text-muted-foreground">{[stars, rating].filter(Boolean).join(' · ')}</span>
          </h3>
          <p className="text-[13px] text-foreground/80">
            {formatDateRange(offer.departure_date, offer.return_date)} · {formatNights(offer.duration_nights)} · z {offer.departure_city} ·{' '}
            {mealLabel(offer.meal_type, grid ? 'short' : 'long')}
          </p>
          <div className="mt-auto flex items-end justify-between gap-3 pt-1">
            <PriceBlock offer={offer} size={grid ? 'md' : 'lg'} />
            {reason && <span className="max-w-[48%] text-right text-xs font-semibold text-deal-foreground">{reason}</span>}
          </div>
        </div>
      </Link>
      <CompareButton
        id={offer.id}
        className="absolute right-2.5 top-2.5 lg:opacity-0 lg:focus-visible:opacity-100 lg:group-hover:opacity-100 lg:aria-pressed:opacity-100"
      />
      </div>
    );
  }

  return (
    <Link href={href} className="flex gap-3 rounded-2xl border border-border bg-card p-2.5 transition-shadow hover:shadow-md">
      <div className="relative flex-none">
        <OfferImage src={offer.image_url} alt={offer.hotel_name} className="h-28 w-24 rounded-[10px] lg:h-32 lg:w-44" />
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <div className="flex justify-between gap-2 text-xs text-muted-foreground">
          <span className="truncate">{placeLabel(offer)}</span>
          <span className="flex-none font-semibold">{providerLabel(offer.provider)}</span>
        </div>
        <h3 className="line-clamp-2 text-[15px] font-bold leading-snug">
          {offer.hotel_name}{' '}
          {(stars || rating) && <span className="text-xs font-medium text-muted-foreground">{[stars, rating].filter(Boolean).join(' · ')}</span>}
        </h3>
        <p className="truncate text-xs text-foreground/80">
          {formatDateRange(offer.departure_date, offer.return_date)} · {formatNights(offer.duration_nights)} · z {offer.departure_city} ·{' '}
          {mealLabel(offer.meal_type, 'short')}
        </p>
        {reason && <p className="hidden truncate text-xs font-semibold text-deal-foreground lg:block">{reason}</p>}
        <div className="mt-auto flex items-end justify-between gap-2 pt-1">
          <PriceBlock offer={offer} size="md" />
          {badge && <span className={cn('rounded-md px-2 py-0.5 text-xs font-bold', DEAL_TONE_CLASS[badge.tone])}>{badge.label}</span>}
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
