/** Zakładka Hotele: ranking hoteli z ofertami do kupienia (backend: app/hotels/ranking.py). */

export interface ScorePart {
  key: 'guests' | 'value' | 'deal' | 'location' | 'choice';
  label: string;
  weight: number;
  score: number;
  why: string;
  data: boolean;
}

export interface HotelWarning {
  code: string;
  level: 'warn' | 'info';
  text: string;
}

export interface RankedHotel {
  name: string;
  country: string;
  region: string | null;
  city: string | null;
  stars: number | null;
  image_url: string | null;
  providers: string[];
  meals: string[];
  offers: number;
  min_pp: number;
  median_pp: number;
  best_deal: number | null;
  hot_deals: number;
  beach_m: number | null;
  transfer_min: number | null;
  tags: string[];
  rating: number | null;
  review_count: number | null;
  score: number;
  score_label: string;
  rank_country: number;
  rank_region: number | null;
  parts: ScorePart[];
  warnings: HotelWarning[];
  highlights: string[];
  rating_dropping: boolean;
}

export interface RatingTrend {
  source: string;
  label: string;
  since: string;
  rating_from: number;
  rating_to: number;
  delta: number;
  count_from: number | null;
  count_to: number | null;
  recent_avg: number | null;
  recent_count: number | null;
  dropping: boolean;
}

export interface RankedHotelFull extends RankedHotel {
  positive_pct: number | null;
  categories: { key: string; label: string; score: number }[];
  sources: { source: string; label: string; rating: number; review_count: number | null }[];
  trends: RatingTrend[];
  peer_median_ppn: number | null;
  peer_label: string | null;
  median_ppn: number;
}

export interface HotelRankingResponse {
  total: number;
  items: RankedHotel[];
  countries: { country: string; hotels: number; min_pp: number; top: string }[];
  regions: { region: string; hotels: number }[];
  hotels_total: number;
}

export interface HotelScoreResponse {
  hotel: RankedHotelFull;
  country_size: number;
  region_size: number | null;
  neighbours: RankedHotel[];
  cheaper_better: RankedHotel[];
}

export type HotelSort = 'score' | 'rating' | 'value' | 'price' | 'deal' | 'reviews' | 'offers';

export const SORTS: { value: HotelSort; label: string; hint: string }[] = [
  { value: 'score', label: 'Najlepsze ogólnie', hint: 'Ocena HolidaysHunter' },
  { value: 'rating', label: 'Najlepiej oceniane', hint: 'Opinie gości (z poprawką na liczbę opinii)' },
  { value: 'value', label: 'Najlepsza cena do standardu', hint: 'Taniej niż hotele o tych samych gwiazdkach' },
  { value: 'price', label: 'Najtańsze', hint: 'Najniższa cena od osoby' },
  { value: 'deal', label: 'Okazje teraz', hint: 'Najwyższy Deal Score wśród ofert' },
  { value: 'reviews', label: 'Najwięcej opinii', hint: 'Najpewniejsze oceny' },
  { value: 'offers', label: 'Najwięcej terminów', hint: 'Najwięcej wariantów do kupienia' },
];

export interface HotelFilters {
  country?: string;
  region?: string;
  q?: string;
  sort: HotelSort;
  stars?: number;
  rating?: number;
  maxPp?: number;
  ai: boolean;
  kids: boolean;
  beach?: number;
  safe: boolean;
}

const n = (v: string | null) => (v && Number(v) > 0 ? Number(v) : undefined);

/** Filtry w adresie (?kraj=Turcja&sort=value...), żeby dało się wrócić i udostępnić. */
export function parseHotelFilters(sp: URLSearchParams): HotelFilters {
  const sort = sp.get('sort') as HotelSort | null;
  return {
    country: sp.get('kraj') || undefined,
    region: sp.get('region') || undefined,
    q: sp.get('q') || undefined,
    sort: sort && SORTS.some((s) => s.value === sort) ? sort : 'score',
    stars: n(sp.get('gwiazdki')),
    rating: n(sp.get('ocena')),
    maxPp: n(sp.get('cena_do')),
    ai: sp.get('ai') === '1',
    kids: sp.get('dzieci') === '1',
    beach: n(sp.get('plaza_do')),
    safe: sp.get('bez_ostrzezen') === '1',
  };
}

export function serializeHotelFilters(f: HotelFilters): string {
  const p = new URLSearchParams();
  if (f.country) p.set('kraj', f.country);
  if (f.region) p.set('region', f.region);
  if (f.q) p.set('q', f.q);
  if (f.sort !== 'score') p.set('sort', f.sort);
  if (f.stars) p.set('gwiazdki', String(f.stars));
  if (f.rating) p.set('ocena', String(f.rating));
  if (f.maxPp) p.set('cena_do', String(f.maxPp));
  if (f.ai) p.set('ai', '1');
  if (f.kids) p.set('dzieci', '1');
  if (f.beach) p.set('plaza_do', String(f.beach));
  if (f.safe) p.set('bez_ostrzezen', '1');
  return p.toString();
}

export function rankingApiParams(f: HotelFilters, offset: number, limit = 30): Record<string, unknown> {
  return {
    country: f.country,
    region: f.region,
    q: f.q,
    sort: f.sort,
    stars_min: f.stars,
    rating_min: f.rating,
    max_pp: f.maxPp,
    meal: f.ai ? 'all_inclusive' : undefined,
    kids: f.kids || undefined,
    beach_max: f.beach,
    hide_warnings: f.safe || undefined,
    limit,
    offset,
  };
}

export const hotelHref = (h: { name: string; country: string }) =>
  `/hotel?${new URLSearchParams({ nazwa: h.name, kraj: h.country }).toString()}`;

/** Kolor oceny 0–100 (te same progi co etykiety z backendu). */
export function scoreTone(score: number): string {
  if (score >= 80) return 'bg-emerald-600 text-white';
  if (score >= 70) return 'bg-emerald-500 text-white';
  if (score >= 60) return 'bg-lime-500 text-white';
  if (score >= 50) return 'bg-amber-500 text-white';
  return 'bg-zinc-500 text-white';
}

export function barTone(score: number): string {
  if (score >= 70) return 'bg-emerald-500';
  if (score >= 50) return 'bg-amber-500';
  return 'bg-rose-500';
}
