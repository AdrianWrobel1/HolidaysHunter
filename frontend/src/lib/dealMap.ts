/**
 * Mapa okazji: typy API, filtry w adresie strony i skale kolorów.
 * Kolory liczymy tu (a nie w CSS), bo MapLibre potrzebuje konkretnych wartości.
 */

export type MapMode = 'cena' | 'okazja';

export interface MapOfferBrief {
  id: string;
  hotel_name: string;
  hotel_stars: number | null;
  hotel_rating: number | null;
  region: string | null;
  city: string | null;
  price_pp: number;
  price_total: number;
  deal_score: number | null;
  discount_pct: number | null;
  departure_date: string;
  nights: number;
  meal_type: string;
  provider: string;
  departure_airport: string;
  image_url: string | null;
}

export interface MapStats {
  offers: number;
  hotels: number;
  min_pp: number;
  median_pp: number;
  best_score: number | null;
  scored: number;
  deals: number;
  best_discount_pct: number | null;
  cheapest: MapOfferBrief;
  best: MapOfferBrief | null;
}

export interface MapCountry extends MapStats {
  name: string;
  iso2: string | null;
  lat: number | null;
  lon: number | null;
  bounds: [number, number, number, number] | null;
  regions: number;
}

export interface MapRegion extends MapStats {
  id: string;
  name: string;
  names: string[];
  country: string;
  lat: number | null;
  lon: number | null;
  approx: boolean;
}

export interface MapResponse {
  generated_at: string;
  total_offers: number;
  total_hotels: number;
  truncated: boolean;
  deal_good: number;
  countries: MapCountry[];
  regions: MapRegion[];
  party: { adults: number | null; children: number | null; label: string | null };
  home_airports: string[];
}

export interface MapHotel extends MapOfferBrief {
  variants: number;
  min_pp: number;
  cheapest_id: string;
  /** położenie hotelu (z biura albo OpenStreetMap); null = nieznane */
  lat: number | null;
  lon: number | null;
  beach_m: number | null;
  transfer_min: number | null;
}

export interface MapRegionDetail {
  country: string;
  regions: string[];
  summary: MapStats | null;
  hotels: MapHotel[];
  hotels_total: number;
  months: { month: string; min_pp: number; median_pp: number; offers: number }[];
  airports: { airport: string; min_pp: number; offers: number }[];
}

export interface MapFlight {
  key: string;
  origin: string;
  origin_name: string;
  destination: string;
  destination_name: string;
  country: string | null;
  depart_date: string;
  return_date: string | null;
  trip_days: number;
  price: number;
  transfers: number;
  airline: string | null;
  booking_url: string | null;
  deal: { score: number | null; discount_pct: number | null; label?: string | null } | null;
  lat: number;
  lon: number;
}

export interface MapFlightsResponse {
  items: MapFlight[];
  unplaced: number;
  origins: string[];
}

// --- filtry w adresie strony --------------------------------------------------------------

export type NightsPreset = 'krotko' | 'tydzien' | 'dlugo' | '';
export const NIGHTS: Record<Exclude<NightsPreset, ''>, { label: string; min: number; max: number }> = {
  krotko: { label: '3–5 nocy', min: 3, max: 5 },
  tydzien: { label: '6–8 nocy', min: 6, max: 8 },
  dlugo: { label: '9–14 nocy', min: 9, max: 14 },
};

export interface MapFilters {
  mode: MapMode;
  /** "2027-07", "lm" (last minute: 21 dni) albo "" (dowolnie) */
  when: string;
  budget?: number;
  nights: NightsPreset;
  airports: string[];
  allInclusive: boolean;
  stars4: boolean;
  rating8: boolean;
  /** pokazuj loty (Aviasales) na mapie */
  flights: boolean;
  /** "mine" = skład z profilu, "2+0" itp. = własny */
  party: string;
}

export const DEFAULT_FILTERS: MapFilters = {
  mode: 'okazja',
  when: '',
  nights: '',
  airports: [],
  allInclusive: false,
  stars4: false,
  rating8: false,
  flights: false,
  party: 'mine',
};

export function parseMapFilters(sp: URLSearchParams): MapFilters {
  const nights = sp.get('noce') as NightsPreset | null;
  const budget = Number(sp.get('budzet'));
  return {
    mode: sp.get('kolor') === 'cena' ? 'cena' : 'okazja',
    when: sp.get('kiedy') || '',
    budget: Number.isFinite(budget) && budget > 0 ? budget : undefined,
    nights: nights && nights in NIGHTS ? nights : '',
    airports: sp.getAll('wylot'),
    allInclusive: sp.get('ai') === '1',
    stars4: sp.get('gwiazdki') === '4',
    rating8: sp.get('ocena') === '8',
    flights: sp.get('loty') === '1',
    party: /^\d\+\d$/.test(sp.get('sklad') || '') ? (sp.get('sklad') as string) : 'mine',
  };
}

export function serializeMapFilters(f: MapFilters): string {
  const sp = new URLSearchParams();
  if (f.mode === 'cena') sp.set('kolor', 'cena');
  if (f.when) sp.set('kiedy', f.when);
  if (f.budget) sp.set('budzet', String(f.budget));
  if (f.nights) sp.set('noce', f.nights);
  f.airports.forEach((a) => sp.append('wylot', a));
  if (f.allInclusive) sp.set('ai', '1');
  if (f.stars4) sp.set('gwiazdki', '4');
  if (f.rating8) sp.set('ocena', '8');
  if (f.flights) sp.set('loty', '1');
  if (f.party !== 'mine') sp.set('sklad', f.party);
  return sp.toString();
}

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;

/** Zakres dat dla wyboru "kiedy". */
export function whenRange(when: string, today = new Date()): { from?: string; to?: string } {
  if (when === 'lm') {
    const to = new Date(today);
    to.setDate(to.getDate() + 21);
    return { from: iso(today), to: iso(to) };
  }
  const m = /^(\d{4})-(\d{2})$/.exec(when);
  if (!m) return {};
  const y = Number(m[1]);
  const mo = Number(m[2]) - 1;
  return { from: iso(new Date(y, mo, 1)), to: iso(new Date(y, mo + 1, 0)) };
}

const monthShort = new Intl.DateTimeFormat('pl-PL', { month: 'short' });
const monthLong = new Intl.DateTimeFormat('pl-PL', { month: 'long', year: 'numeric' });

/** Najbliższe 12 miesięcy jako "2027-07" + etykieta "lip". */
export function upcomingMonths(today = new Date(), count = 12): { value: string; label: string; long: string; year: number }[] {
  return Array.from({ length: count }, (_, i) => {
    const d = new Date(today.getFullYear(), today.getMonth() + i, 1);
    const value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
    return { value, label: monthShort.format(d).replace('.', ''), long: monthLong.format(d), year: d.getFullYear() };
  });
}

export function monthLabel(value: string, style: 'short' | 'long' = 'short'): string {
  const m = /^(\d{4})-(\d{2})$/.exec(value);
  if (!m) return value;
  const d = new Date(Number(m[1]), Number(m[2]) - 1, 1);
  return (style === 'long' ? monthLong : monthShort).format(d).replace('.', '');
}

export function whenLabel(when: string): string {
  if (!when) return 'Dowolny termin';
  if (when === 'lm') return 'Last minute (21 dni)';
  return monthLabel(when, 'long');
}

/** Parametry zapytania o jedno miejsce z mapy. */
export function regionApiParams(f: MapFilters, region: { country: string; names: string[] }): URLSearchParams {
  const p = mapApiParams(f);
  p.set('country', region.country);
  p.set('regions', region.names.length ? region.names.join('|') : '');
  return p;
}

/** Parametry API wspólne dla /api/map/destinations i /api/map/region. */
export function mapApiParams(f: MapFilters): URLSearchParams {
  const sp = new URLSearchParams();
  const { from, to } = whenRange(f.when);
  if (from) sp.set('date_from', from);
  if (to) sp.set('date_to', to);
  if (f.nights) {
    sp.set('nights_min', String(NIGHTS[f.nights].min));
    sp.set('nights_max', String(NIGHTS[f.nights].max));
  }
  if (f.budget) sp.set('budget_pp', String(f.budget));
  if (f.airports.length) sp.set('airports', f.airports.join(','));
  if (f.allInclusive) sp.set('meals', 'all_inclusive');
  if (f.stars4) sp.set('stars_min', '4');
  if (f.rating8) sp.set('rating_min', '8');
  if (f.party === 'mine') sp.set('party', 'mine');
  else {
    const [a, c] = f.party.split('+');
    sp.set('party', 'custom');
    sp.set('adults', a);
    sp.set('children', c);
  }
  return sp;
}

/** Link do wyszukiwarki z tymi samymi filtrami, zawężony do kraju/regionu. */
export function searchHref(f: MapFilters, country: string, regions: string[] = []): string {
  const sp = new URLSearchParams();
  sp.append('kraj', country);
  regions.filter(Boolean).forEach((r) => sp.append('region', r));
  f.airports.forEach((a) => sp.append('wylot', a));
  if (f.allInclusive) sp.append('wyzywienie', 'all_inclusive');
  const { from, to } = whenRange(f.when);
  if (from) sp.set('od', from);
  if (to) sp.set('do', to);
  if (f.nights) {
    sp.set('noce_od', String(NIGHTS[f.nights].min));
    sp.set('noce_do', String(NIGHTS[f.nights].max));
  }
  if (f.stars4) sp.set('gwiazdki', '4');
  if (f.rating8) sp.set('ocena_od', '8');
  if (f.budget) sp.set('cena_do', String(f.budget));
  if (f.party !== 'mine') {
    const [a, c] = f.party.split('+');
    sp.set('dorosli', a);
    sp.set('dzieci', c);
  }
  return `/?${sp.toString()}`;
}

// --- kolory ----------------------------------------------------------------------------------

export interface Swatch {
  bg: string;
  fg: string;
  label: string;
}

/** Cena: zielony = tanio, czerwony = drogo (względem tego, co widać na mapie). */
const PRICE_SWATCHES: Swatch[] = [
  { bg: '#059669', fg: '#ffffff', label: 'najtaniej' },
  { bg: '#65a30d', fg: '#ffffff', label: 'tanio' },
  { bg: '#eab308', fg: '#1c1917', label: 'średnio' },
  { bg: '#f97316', fg: '#1c1917', label: 'drożej' },
  { bg: '#dc2626', fg: '#ffffff', label: 'najdrożej' },
];

/** Okazja (Deal Score, 50 = typowa cena): im ciemniejsza zieleń, tym większa okazja. */
const DEAL_STEPS: { min: number; swatch: Swatch }[] = [
  { min: 80, swatch: { bg: '#7c3aed', fg: '#ffffff', label: 'super okazja (80+)' } },
  { min: 70, swatch: { bg: '#059669', fg: '#ffffff', label: 'okazja (70–79)' } },
  { min: 60, swatch: { bg: '#34d399', fg: '#052e1c', label: 'dobra cena (60–69)' } },
  { min: 45, swatch: { bg: '#d6d3d1', fg: '#1c1917', label: 'typowa cena' } },
  { min: 0, swatch: { bg: '#fca5a5', fg: '#450a0a', label: 'drożej niż zwykle' } },
];
const NO_SCORE: Swatch = { bg: '#a8a29e', fg: '#ffffff', label: 'za mało danych' };

export const DEAL_LEGEND: Swatch[] = [...DEAL_STEPS.map((s) => s.swatch), NO_SCORE];

export function dealSwatch(score: number | null | undefined): Swatch {
  if (score === null || score === undefined) return NO_SCORE;
  return (DEAL_STEPS.find((s) => score >= s.min) ?? DEAL_STEPS[DEAL_STEPS.length - 1]).swatch;
}

/** Progi cen (kwintyle) dla aktualnie pokazanych kierunków. */
export function priceBreaks(prices: number[]): number[] {
  const s = [...prices].sort((a, b) => a - b);
  if (s.length < 2) return [];
  const q = (p: number) => s[Math.min(s.length - 1, Math.floor(p * s.length))];
  const breaks = [q(0.2), q(0.4), q(0.6), q(0.8)];
  // równe progi (mało danych) zlewają klasy – zostaw tylko rosnące
  return breaks.filter((b, i) => i === 0 || b > breaks[i - 1]);
}

export function priceSwatch(price: number, breaks: number[]): Swatch {
  if (!breaks.length) return PRICE_SWATCHES[0];
  const idx = breaks.findIndex((b) => price < b);
  const cls = idx === -1 ? breaks.length : idx;
  // rozciągnij klasy na całą paletę, gdy progów jest mniej niż 4
  const scaled = breaks.length === 4 ? cls : Math.round((cls / breaks.length) * 4);
  return PRICE_SWATCHES[scaled];
}

export function priceLegend(breaks: number[]): { swatch: Swatch; text: string }[] {
  if (!breaks.length) return [{ swatch: PRICE_SWATCHES[0], text: 'jedna cena' }];
  const fmt = (n: number) => `${Math.round(n / 100) / 10} tys.`.replace('.', ',').replace(',0 ', ' ');
  const out: { swatch: Swatch; text: string }[] = [];
  for (let i = 0; i <= breaks.length; i++) {
    const text = i === 0 ? `< ${fmt(breaks[0])}` : i === breaks.length ? `≥ ${fmt(breaks[i - 1])}` : `${fmt(breaks[i - 1])}–${fmt(breaks[i])}`;
    out.push({ swatch: priceSwatch(i === 0 ? breaks[0] - 1 : breaks[i - 1], breaks), text });
  }
  return out;
}

/** Krótka cena na pinezkę: "2,4 tys." albo "980 zł". */
export function compactPrice(n: number): string {
  if (n < 1000) return `${Math.round(n)} zł`;
  const k = Math.round(n / 100) / 10;
  return `${String(k).replace('.', ',')} tys.`;
}

// --- lotniska w Polsce (łuk "skąd lecisz") ----------------------------------------------------

export const PL_AIRPORTS: Record<string, [number, number]> = {
  Warszawa: [20.97, 52.17],
  'Warszawa-Modlin': [20.65, 52.45],
  Katowice: [19.08, 50.47],
  Kraków: [19.78, 50.08],
  Gdańsk: [18.47, 54.38],
  Wrocław: [16.89, 51.1],
  Poznań: [16.83, 52.42],
  Łódź: [19.4, 51.72],
  Rzeszów: [22.02, 50.11],
  Lublin: [22.71, 51.24],
  Bydgoszcz: [17.98, 53.1],
  Szczecin: [14.9, 53.58],
  'Olsztyn-Mazury': [20.94, 53.48],
  'Zielona Góra': [15.8, 52.14],
  Radom: [21.21, 51.39],
};

/** Punkty łuku po wielkim kole (do linii "lot" na mapie). */
export function greatCircle(from: [number, number], to: [number, number], steps = 64): [number, number][] {
  const rad = Math.PI / 180;
  const [lon1, lat1] = [from[0] * rad, from[1] * rad];
  const [lon2, lat2] = [to[0] * rad, to[1] * rad];
  const d =
    2 *
    Math.asin(
      Math.sqrt(Math.sin((lat2 - lat1) / 2) ** 2 + Math.cos(lat1) * Math.cos(lat2) * Math.sin((lon2 - lon1) / 2) ** 2),
    );
  if (d === 0) return [from, to];
  const pts: [number, number][] = [];
  for (let i = 0; i <= steps; i++) {
    const f = i / steps;
    const a = Math.sin((1 - f) * d) / Math.sin(d);
    const b = Math.sin(f * d) / Math.sin(d);
    const x = a * Math.cos(lat1) * Math.cos(lon1) + b * Math.cos(lat2) * Math.cos(lon2);
    const y = a * Math.cos(lat1) * Math.sin(lon1) + b * Math.cos(lat2) * Math.sin(lon2);
    const z = a * Math.sin(lat1) + b * Math.sin(lat2);
    pts.push([Math.atan2(y, x) / rad, Math.atan2(z, Math.sqrt(x * x + y * y)) / rad]);
  }
  return pts;
}
