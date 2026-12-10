'use client';

import { useQuery } from '@tanstack/react-query';

import { fetchOffers } from '@/lib/api';
import { mealLabel } from '@/lib/format';
import type { OfferDetailResponse, OfferQueryParams } from '@/types/api';

const monthName = new Intl.DateTimeFormat('pl-PL', { month: 'long' });

function monthBounds(iso: string): { from: string; to: string } {
  const [y, m] = iso.slice(0, 10).split('-').map(Number);
  const last = new Date(y, m, 0).getDate();
  const mm = String(m).padStart(2, '0');
  return { from: `${y}-${mm}-01`, to: `${y}-${mm}-${String(last).padStart(2, '0')}` };
}

/** Podobne oferty: ten sam kraj, ±1 noc, ten sam standard i wyżywienie, ten sam miesiąc wylotu. */
export function similarQuery(o: OfferDetailResponse): { params: OfferQueryParams; label: string } {
  const { from, to } = monthBounds(o.departure_date);
  return {
    params: {
      country: o.country,
      duration_min: Math.max(1, o.duration_nights - 1),
      duration_max: o.duration_nights + 1,
      meal_type: o.meal_type,
      hotel_stars: o.hotel_stars ?? undefined,
      adults: o.adults,
      date_from: from,
      date_to: to,
      page_size: 100,
      sort_by: 'price_per_person',
      sort_order: 'asc',
    },
    label: [
      o.country,
      `${o.duration_nights}±1 nocy`,
      o.hotel_stars ? `${o.hotel_stars}★` : null,
      mealLabel(o.meal_type),
      monthName.format(new Date(o.departure_date)),
    ]
      .filter(Boolean)
      .join(', '),
  };
}

export function useSimilarOffers(offer: OfferDetailResponse | undefined) {
  const q = offer ? similarQuery(offer) : null;
  const res = useQuery({
    queryKey: ['similar', q?.params],
    queryFn: () => fetchOffers(q!.params),
    enabled: !!q,
  });
  const others = res.data?.offers.filter((o) => o.id !== offer?.id) ?? [];
  return { ...res, others, label: q?.label ?? '' };
}

/** Inne terminy tego samego hotelu w tym samym biurze. */
export function useSameHotel(offer: OfferDetailResponse | undefined) {
  const res = useQuery({
    queryKey: ['same-hotel', offer?.provider, offer?.hotel_name],
    queryFn: () =>
      fetchOffers({
        search: offer!.hotel_name,
        provider: offer!.provider,
        page_size: 50,
        sort_by: 'departure_date',
        sort_order: 'asc',
      }),
    enabled: !!offer && offer.hotel_name.length >= 2,
  });
  const dates = res.data?.offers.filter((o) => o.hotel_name === offer?.hotel_name) ?? [];
  return { ...res, dates };
}
