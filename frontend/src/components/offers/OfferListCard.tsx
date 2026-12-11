import Link from 'next/link';

import { Badge } from '@/components/ui/badge';
import {
  formatDateRange,
  formatNights,
  formatPrice,
  formatRating,
  mealLabel,
  placeLabel,
  providerLabel,
} from '@/lib/format';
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
  variant?: 'featured' | 'compact';
  deal?: DealHint | null;
}

export function OfferListCard({ offer, variant = 'compact', deal }: Props) {
  const people = offer.adults + offer.children;
  const rating = formatRating(offer.hotel_rating);
  const stars = offer.hotel_stars ? `${offer.hotel_stars}★` : null;
  const href = `/oferta/${offer.id}`;

  if (variant === 'featured') {
    return (
      <Link href={href} className="block overflow-hidden rounded-2xl border border-border bg-card">
        <div className="relative">
          <OfferImage src={offer.image_url} alt={offer.hotel_name} className="aspect-video w-full" />
          {deal && (
            <Badge variant="deal" className="absolute left-2.5 top-2.5 bg-card text-deal-foreground">
              {deal.badge}
            </Badge>
          )}
        </div>
        <div className="flex flex-col gap-1.5 px-3.5 pb-3.5 pt-3">
          <div className="flex justify-between gap-2 text-xs text-muted-foreground">
            <span className="truncate">{placeLabel(offer)}</span>
            <span className="font-semibold">{providerLabel(offer.provider)}</span>
          </div>
          <h3 className="text-[17px] font-bold leading-snug tracking-tight">
            {offer.hotel_name}{' '}
            <span className="text-[13px] font-medium text-muted-foreground">
              {[stars, rating].filter(Boolean).join(' · ')}
            </span>
          </h3>
          <p className="text-[13px] text-foreground/80">
            {formatDateRange(offer.departure_date, offer.return_date)} · {formatNights(offer.duration_nights)} · wylot z{' '}
            {offer.departure_city} · {mealLabel(offer.meal_type)}
          </p>
          <div className="mt-1 flex items-end justify-between gap-3">
            <div className="tabular">
              <span className="text-[22px] font-bold">{formatPrice(offer.price_per_person, offer.currency)}</span>
              <span className="text-[13px] text-muted-foreground"> / os.</span>
              <div className="text-xs text-muted-foreground">
                {formatPrice(offer.price_total, offer.currency)} za {people} os.
              </div>
            </div>
            {deal?.reason && <span className="max-w-[45%] text-right text-xs font-semibold text-deal-foreground">{deal.reason}</span>}
          </div>
        </div>
      </Link>
    );
  }

  return (
    <Link href={href} className="flex gap-3 rounded-2xl border border-border bg-card p-2.5">
      <OfferImage src={offer.image_url} alt={offer.hotel_name} className="h-28 w-24 flex-none rounded-[10px]" />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <div className="flex justify-between gap-2 text-xs text-muted-foreground">
          <span className="truncate">{placeLabel(offer)}</span>
          <span className="flex-none font-semibold">{providerLabel(offer.provider)}</span>
        </div>
        <h3 className="line-clamp-2 text-[15px] font-bold leading-snug">
          {offer.hotel_name} {stars && <span className="text-xs font-medium text-muted-foreground">{stars}</span>}
        </h3>
        <p className="truncate text-xs text-foreground/80">
          {formatDateRange(offer.departure_date, offer.return_date)} · {formatNights(offer.duration_nights)} · z{' '}
          {offer.departure_city} · {mealLabel(offer.meal_type, 'short')}
        </p>
        <div className="mt-auto flex items-end justify-between gap-2 pt-1">
          <div className="tabular leading-tight">
            <span className="text-lg font-bold">{formatPrice(offer.price_per_person, offer.currency)}</span>
            <span className="text-xs text-muted-foreground"> / os.</span>
            <div className="text-[11px] text-muted-foreground">
              {formatPrice(offer.price_total, offer.currency)} za {people} os.
            </div>
          </div>
          {deal && <Badge variant="deal">{deal.badge}</Badge>}
        </div>
      </div>
    </Link>
  );
}

export function OfferListCardSkeleton({ featured = false }: { featured?: boolean }) {
  return (
    <div
      aria-hidden="true"
      className={cn('animate-pulse rounded-2xl border border-border bg-card', featured ? 'h-[340px]' : 'h-[134px]')}
    />
  );
}
