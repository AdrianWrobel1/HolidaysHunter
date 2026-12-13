import type { OfferQueryParams } from '@/types/api';

/**
 * Filtry wyszukiwarki trzymamy w adresie strony (po polsku), żeby dało się wysłać link
 * i używać "wstecz". Ten moduł tłumaczy adres na parametry API i z powrotem.
 */
export interface SearchFilters {
  countries: string[];
  regions?: string[];
  departureCities: string[];
  meals: string[];
  providers: string[];
  dateFrom?: string;
  dateTo?: string;
  nightsMin?: number;
  nightsMax?: number;
  starsMin?: number;
  priceMin?: number;
  priceMax?: number;
  ratingMin?: number;
  dealMin?: number;
  /** min. % taniej niż zwykle */
  valueMin?: number;
  query?: string;
  adults?: number;
  children?: number;
  transport?: string;
  /** budżet na cały wyjazd (cena oferty za cały skład) */
  priceTotalMax?: number;
  /** plaża (OpenStreetMap) najwyżej N m od hotelu */
  beachMax?: number;
  /** dojazd z lotniska najwyżej N min */
  transferMax?: number;
  /** udogodnienia hotelu, wszystkie wymagane (aquapark, brodzik, ...) */
  hotelTags?: string[];
  sort: SortKey;
}

export const SORTS = {
  okazja: { label: 'Najlepsza okazja', sort_by: 'deal_score', sort_order: 'desc' },
  taniej: { label: 'Najwięcej % taniej', sort_by: 'value_pct', sort_order: 'desc' },
  cena: { label: 'Najtańsze', sort_by: 'price_per_person', sort_order: 'asc' },
  termin: { label: 'Najbliższy termin', sort_by: 'departure_date', sort_order: 'asc' },
  termin_pozno: { label: 'Najpóźniejszy termin', sort_by: 'departure_date', sort_order: 'desc' },
  ocena: { label: 'Najlepiej oceniane', sort_by: 'hotel_rating', sort_order: 'desc' },
  gwiazdki: { label: 'Najwięcej gwiazdek', sort_by: 'hotel_stars', sort_order: 'desc' },
  najdrozsze: { label: 'Najdroższe', sort_by: 'price_per_person', sort_order: 'desc' },
  cena_calosc: { label: 'Najniższa cena łączna', sort_by: 'price_total', sort_order: 'asc' },
  najdluzej: { label: 'Najdłuższe pobyty', sort_by: 'duration_nights', sort_order: 'desc' },
  najkrocej: { label: 'Najkrótsze pobyty', sort_by: 'duration_nights', sort_order: 'asc' },
  plaza: { label: 'Najbliżej plaży', sort_by: 'beach_m', sort_order: 'asc' },
  transfer: { label: 'Najkrótszy transfer', sort_by: 'transfer_min', sort_order: 'asc' },
} as const;
export type SortKey = keyof typeof SORTS;
export const DEFAULT_SORT: SortKey = 'okazja';

const KEYS = {
  countries: 'kraj',
  regions: 'region',
  departureCities: 'wylot',
  meals: 'wyzywienie',
  providers: 'biuro',
  dateFrom: 'od',
  dateTo: 'do',
  nightsMin: 'noce_od',
  nightsMax: 'noce_do',
  starsMin: 'gwiazdki',
  priceMin: 'cena_od',
  priceMax: 'cena_do',
  ratingMin: 'ocena_od',
  dealMin: 'okazja_od',
  valueMin: 'taniej_od',
  query: 'q',
  adults: 'dorosli',
  children: 'dzieci',
  transport: 'transport',
  priceTotalMax: 'cena_calosc_do',
  beachMax: 'plaza_do',
  transferMax: 'transfer_do',
  hotelTags: 'hotel',
  sort: 'sort',
} as const;

const num = (v: string | null) => {
  if (v === null || v === '') return undefined;
  const n = Number(v);
  return Number.isFinite(n) && n > 0 ? n : undefined;
};
/** Jak num, ale dopuszcza 0 ("bez dzieci" to też ograniczenie). */
const intOrUndef = (v: string | null) => {
  if (v === null || v === '') return undefined;
  const n = Number(v);
  return Number.isInteger(n) && n >= 0 ? n : undefined;
};
const isoDate = (v: string | null) => (v && /^\d{4}-\d{2}-\d{2}$/.test(v) ? v : undefined);

export function parseFilters(sp: URLSearchParams): SearchFilters {
  const sort = sp.get(KEYS.sort);
  return {
    countries: sp.getAll(KEYS.countries),
    regions: sp.getAll(KEYS.regions),
    departureCities: sp.getAll(KEYS.departureCities),
    meals: sp.getAll(KEYS.meals),
    providers: sp.getAll(KEYS.providers),
    dateFrom: isoDate(sp.get(KEYS.dateFrom)),
    dateTo: isoDate(sp.get(KEYS.dateTo)),
    nightsMin: num(sp.get(KEYS.nightsMin)),
    nightsMax: num(sp.get(KEYS.nightsMax)),
    starsMin: num(sp.get(KEYS.starsMin)),
    priceMin: num(sp.get(KEYS.priceMin)),
    priceMax: num(sp.get(KEYS.priceMax)),
    ratingMin: num(sp.get(KEYS.ratingMin)),
    dealMin: num(sp.get(KEYS.dealMin)),
    valueMin: num(sp.get(KEYS.valueMin)),
    query: (sp.get(KEYS.query) || '').trim() || undefined,
    adults: num(sp.get(KEYS.adults)),
    children: intOrUndef(sp.get(KEYS.children)),
    transport: sp.get(KEYS.transport) || undefined,
    priceTotalMax: num(sp.get(KEYS.priceTotalMax)),
    beachMax: num(sp.get(KEYS.beachMax)),
    transferMax: num(sp.get(KEYS.transferMax)),
    hotelTags: sp.getAll(KEYS.hotelTags),
    sort: sort && sort in SORTS ? (sort as SortKey) : DEFAULT_SORT,
  };
}

export function serializeFilters(f: SearchFilters): string {
  const sp = new URLSearchParams();
  (['countries', 'regions', 'departureCities', 'meals', 'providers', 'hotelTags'] as const).forEach((k) =>
    (f[k] ?? []).forEach((v) => sp.append(KEYS[k], v)),
  );
  ([
    'query',
    'dateFrom',
    'dateTo',
    'nightsMin',
    'nightsMax',
    'starsMin',
    'ratingMin',
    'dealMin',
    'valueMin',
    'priceMin',
    'priceMax',
    'adults',
    'children',
    'transport',
    'priceTotalMax',
    'beachMax',
    'transferMax',
  ] as const).forEach((k) => {
    const v = f[k];
    if (v !== undefined && v !== '') sp.set(KEYS[k], String(v));
  });
  if (f.sort !== DEFAULT_SORT) sp.set(KEYS.sort, f.sort);
  return sp.toString();
}

export function toQueryParams(f: SearchFilters): OfferQueryParams {
  const sort = SORTS[f.sort];
  return {
    country: f.countries.length ? f.countries : undefined,
    region: f.regions?.length ? f.regions : undefined,
    departure_city: f.departureCities.length ? f.departureCities : undefined,
    meal_type: f.meals.length ? f.meals : undefined,
    provider: f.providers.length ? f.providers : undefined,
    date_from: f.dateFrom,
    date_to: f.dateTo,
    duration_min: f.nightsMin,
    duration_max: f.nightsMax,
    hotel_stars_min: f.starsMin,
    price_min: f.priceMin,
    price_max: f.priceMax,
    hotel_rating_min: f.ratingMin,
    deal_score_min: f.dealMin,
    value_min: f.valueMin,
    search: f.query && f.query.length >= 2 ? f.query : undefined,
    adults: f.adults,
    children: f.children,
    transport_type: f.transport,
    price_total_max: f.priceTotalMax,
    beach_max_m: f.beachMax,
    transfer_max_min: f.transferMax,
    hotel_tag: f.hotelTags?.length ? f.hotelTags : undefined,
    sort_by: sort.sort_by,
    sort_order: sort.sort_order,
    available_only: true,
  };
}

/** Liczba aktywnych filtrów (bez sortowania), do plakietki na przycisku "Filtry". */
export function countActive(f: SearchFilters): number {
  return (
    f.countries.length +
    (f.regions?.length ?? 0) +
    f.departureCities.length +
    f.meals.length +
    f.providers.length +
    (f.hotelTags?.length ?? 0) +
    [
      f.dateFrom || f.dateTo,
      f.nightsMin || f.nightsMax,
      f.starsMin,
      f.priceMin || f.priceMax,
      f.ratingMin,
      f.dealMin,
      f.valueMin,
      f.query,
      f.adults,
      f.children !== undefined,
      f.transport,
      f.priceTotalMax,
      f.beachMax,
      f.transferMax,
    ].filter(Boolean).length
  );
}

const monthShort = new Intl.DateTimeFormat('pl-PL', { month: 'short' });

/** Jednolinijkowe podsumowanie wyszukiwania do "paska wyszukiwania". */
export function summarize(f: SearchFilters): { where: string; details: string } {
  const place = [...f.countries, ...(f.regions ?? [])];
  const where = f.query ? `„${f.query}”${place.length ? ` · ${place.join(', ')}` : ''}` : place.length ? place.join(', ') : 'Wszystkie kierunki';
  const parts: string[] = [];
  if (f.dateFrom || f.dateTo) {
    const m = (iso?: string) => (iso ? monthShort.format(new Date(iso)).replace('.', '') : '…');
    parts.push(f.dateFrom && f.dateTo && m(f.dateFrom) === m(f.dateTo) ? m(f.dateFrom) : `${m(f.dateFrom)}–${m(f.dateTo)}`);
  } else {
    parts.push('dowolny termin');
  }
  if (f.nightsMin || f.nightsMax) {
    parts.push(
      f.nightsMin && f.nightsMax ? `${f.nightsMin}–${f.nightsMax} nocy` : f.nightsMin ? `od ${f.nightsMin} nocy` : `do ${f.nightsMax} nocy`,
    );
  }
  if (f.adults) parts.push(f.adults === 1 ? '1 dorosły' : `${f.adults} dorosłych`);
  if (f.children) parts.push(f.children === 1 ? '1 dziecko' : `${f.children} dzieci`);
  if (f.departureCities.length) parts.push(`z ${f.departureCities.join(', ')}`);
  return { where, details: parts.join(' · ') };
}

export const EMPTY_FILTERS: SearchFilters = { countries: [], regions: [], departureCities: [], meals: [], providers: [], sort: DEFAULT_SORT };
