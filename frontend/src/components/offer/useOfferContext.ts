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
      // Cena za osobę zależy od składu (zniżki dla dzieci), więc porównujemy ten sam skład.
      children: o.children,
      // Pakiet z przelotem i bez przelotu to inne usługi, więc nie mieszamy ich w medianie.
      transport_type: o.transport_type,
      date_from: from,
      date_to: to,
      page_size: 100,
      // Sortowanie po dacie, nie po cenie: jeśli trzeba uciąć wyniki, próbka nie jest zaniżona.
      sort_by: 'departure_date',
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

const MAX_PAGES = 5;

/** Pobiera wszystkie strony wyników (maks. 500 ofert), żeby mediana liczyła się z pełnego zbioru. */
async function fetchAllPages(params: OfferQueryParams) {
  const first = await fetchOffers({ ...params, page: 1 });
  const pages = Math.min(first.total_pages, MAX_PAGES);
  const rest = await Promise.all(
    Array.from({ length: pages - 1 }, (_, i) => fetchOffers({ ...params, page: i + 2 })),
  );
  return { ...first, offers: [first, ...rest].flatMap((r) => r.offers) };
}

export function useSimilarOffers(offer: OfferDetailResponse | undefined) {
  const q = offer ? similarQuery(offer) : null;
  const res = useQuery({
    queryKey: ['similar', q?.params],
    queryFn: () => fetchAllPages(q!.params),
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
