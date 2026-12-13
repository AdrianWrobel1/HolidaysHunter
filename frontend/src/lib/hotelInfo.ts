/** Udogodnienia hotelu, plaża i transfer (backend: app/hotels) oraz szukanie zdaniem. */

export const HOTEL_TAGS: { code: string; label: string; short: string; icon: string; kids?: boolean }[] = [
  { code: 'aquapark', label: 'Aquapark', short: 'Aquapark', icon: '🌊', kids: true },
  { code: 'zjezdzalnie', label: 'Zjeżdżalnie', short: 'Zjeżdżalnie', icon: '🛝', kids: true },
  { code: 'brodzik', label: 'Brodzik / basen dla dzieci', short: 'Brodzik', icon: '👶', kids: true },
  { code: 'animacje_dzieci', label: 'Animacje dla dzieci', short: 'Animacje', icon: '🎈', kids: true },
  { code: 'miniclub', label: 'Mini club', short: 'Mini club', icon: '🧸', kids: true },
  { code: 'plac_zabaw', label: 'Plac zabaw', short: 'Plac zabaw', icon: '🏰', kids: true },
  { code: 'przy_plazy', label: 'Przy plaży (wg biura)', short: 'Przy plaży', icon: '🏖️' },
  { code: 'piaszczysta_plaza', label: 'Piaszczysta plaża', short: 'Piasek', icon: '🏝️' },
  { code: 'dla_rodzin', label: 'Hotel dla rodzin', short: 'Rodzinny', icon: '👨‍👩‍👧' },
  { code: 'dla_doroslych', label: 'Tylko dla dorosłych', short: '16+/18+', icon: '🍸' },
];
export const TAG_BY_CODE = Object.fromEntries(HOTEL_TAGS.map((t) => [t.code, t]));
/** Tagi do filtra (bez "przy plaży" – od tego jest odległość od plaży). */
export const FILTER_TAGS = HOTEL_TAGS.filter((t) => t.code !== 'przy_plazy');

export const BEACH_OPTIONS = [
  { value: 200, label: 'przy plaży (do 200 m)' },
  { value: 500, label: 'do 500 m' },
  { value: 1000, label: 'do 1 km' },
  { value: 2000, label: 'do 2 km' },
];
export const TRANSFER_OPTIONS = [
  { value: 30, label: 'do 30 min' },
  { value: 60, label: 'do 1 h' },
  { value: 90, label: 'do 1,5 h' },
  { value: 120, label: 'do 2 h' },
];

export function beachText(m: number | null | undefined): string | null {
  if (m === null || m === undefined) return null;
  if (m <= 50) return 'plaża tuż obok';
  if (m < 1000) return `${Math.max(50, Math.round(m / 50) * 50)} m do plaży`;
  return `${(m / 1000).toFixed(1).replace('.', ',')} km do plaży`;
}

export function transferText(min: number | null | undefined): string | null {
  if (min === null || min === undefined) return null;
  if (min < 60) return `${min} min z lotniska`;
  const h = Math.floor(min / 60);
  const r = min % 60;
  return `${h} h${r ? ` ${r} min` : ''} z lotniska`;
}

export interface HotelInfo {
  features: { code: string; label: string }[];
  latitude: number | null;
  longitude: number | null;
  coords_source: string | null;
  beach_m: number | null;
  beach_name: string | null;
  beach_checked: boolean;
  airport_iata: string | null;
  airport_name: string | null;
  transfer_min: number | null;
  transfer_km: number | null;
  transfer_source: string | null;
  transfer_checked: boolean;
  agency_says_beach: boolean;
}

export interface NlSearchResult {
  query: string;
  source: 'gemini' | 'rules';
  filters: Record<string, string | number | (string | number)[]>;
  chips: { key: string; label: string }[];
  budget_basis: 'per_person' | 'total' | null;
  not_understood: string[];
  warnings: string[];
}

async function send<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api${path}`, {
    method,
    credentials: 'same-origin',
    cache: 'no-store',
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (res.status === 401 && typeof window !== 'undefined') {
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
  }
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(typeof data.detail === 'string' ? data.detail : `Błąd serwera (${res.status})`);
  }
  return res.json();
}

export const fetchHotelInfo = (offerId: string) => send<HotelInfo>('GET', `/hotel-info/offer/${offerId}`);
export const parseSentence = (query: string) => send<NlSearchResult>('POST', '/search/parse', { query });
export const fetchHotelInfoStatus = () =>
  send<{ hotels: number; beach_checked: number; transfer_known: number }>('GET', '/hotel-info/status');

/** Filtry z backendu (klucze adresu) -> query string strony wyszukiwania. */
export function sentenceToQuery(r: NlSearchResult, opts: { sort?: string; budgetTotal?: boolean } = {}): string {
  const sp = new URLSearchParams();
  for (const [k, v] of Object.entries(r.filters)) {
    let key = k;
    if (opts.budgetTotal && k === 'cena_do') key = 'cena_calosc_do';
    if (Array.isArray(v)) v.forEach((x) => sp.append(key, String(x)));
    else sp.set(key, String(v));
  }
  sp.set('zdanie', r.query);
  if (opts.sort) sp.set('sort', opts.sort);
  return sp.toString();
}
