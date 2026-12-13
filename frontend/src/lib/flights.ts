// Loty: typy i wywołania /api/flights. Osobny plik, żeby nie mieszać z API ofert.

export interface FlightDeal {
  score: number | null;
  label: string;
  discount_pct: number | null;
  typical_price: number | null;
  lowest_seen: number | null;
  sample_size: number;
  confidence: 'niska' | 'średnia' | 'wysoka' | null;
  z: number | null;
  is_lowest: boolean;
  drop_pct: number | null;
  stats_source: 'history' | 'calendar' | null;
  reasons: string[];
  warnings: { code: string; label: string }[];
}

export interface FlightFare {
  key: string;
  origin: string;
  origin_name: string;
  origin_airport: string | null;
  destination: string;
  destination_name: string;
  destination_airport: string | null;
  country: string | null;
  country_code: string | null;
  depart_date: string;
  return_date: string | null;
  trip_days: number;
  trip_type: string;
  price: number;
  airline: string | null;
  flight_number: string | null;
  transfers: number;
  return_transfers: number | null;
  duration_minutes: number | null;
  departure_at: string | null;
  return_at: string | null;
  booking_url: string | null;
  found_on: string | null;
  gate: string | null;
  observed_at: string | null;
  deal: FlightDeal | null;
}

export interface FlightsStatus {
  enabled: boolean;
  affiliate: boolean;
  origins: string[];
  interval_minutes: number;
  fares_stored: number;
  routes: number;
  last_observed_at: string | null;
  last_collect: { finished_at?: string; fares?: number; errors?: string[] } | null;
  collecting: boolean;
}

export interface Airport {
  code: string;
  name: string;
}

export interface PlaceHit {
  code: string;
  name: string;
  country: string | null;
  country_code: string | null;
}

export interface AnywhereResponse {
  items: FlightFare[];
  total_destinations: number;
  searched_months: string[];
  source_note: string;
}

export interface CalendarResponse {
  origin: string;
  origin_name: string;
  destination: string;
  destination_name: string;
  month: string;
  days: { date: string; fare: FlightFare | null; cheapest: boolean }[];
  min_price: number | null;
  median_price: number | null;
  days_with_price: number;
}

export interface RouteHistory {
  origin_name: string;
  destination_name: string;
  points: { date: string; min_price: number; fares: number }[];
  observations: number;
  median_price: number | null;
  min_price: number | null;
  max_price: number | null;
}

export interface FlightWatch {
  id: string;
  name: string;
  origins: string[];
  origin_names: string[];
  destinations: string[];
  destination_names: string[];
  date_from: string | null;
  date_to: string | null;
  one_way: boolean;
  min_days: number | null;
  max_days: number | null;
  max_price: number | null;
  min_discount_pct: number | null;
  direct_only: boolean;
  avoid_night: boolean;
  is_active: boolean;
}

export type FlightWatchInput = Omit<FlightWatch, 'id' | 'origin_names' | 'destination_names'>;

async function call<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await fetch(`/api/flights${path}`, {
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
    const detail = Array.isArray(data.detail) ? data.detail.map((d: { msg?: string }) => d.msg?.replace(/^Value error, /, '')).join(' ') : data.detail;
    throw new Error(typeof detail === 'string' && detail ? detail : `Błąd serwera (${res.status})`);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

function qs(params: Record<string, unknown>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v === undefined || v === null || v === '' || v === false) return;
    sp.set(k, Array.isArray(v) ? v.join(',') : String(v));
  });
  const s = sp.toString();
  return s ? `?${s}` : '';
}

export const fetchFlightsStatus = () => call<FlightsStatus>('GET', '/status');
export const fetchAirports = () => call<Airport[]>('GET', '/airports');
export const searchPlaces = (q: string) => call<PlaceHit[]>('GET', `/places${qs({ q })}`);

export interface AnywhereParams {
  origins: string[];
  date_from?: string;
  date_to?: string;
  one_way?: boolean;
  min_days?: number;
  max_days?: number;
  direct?: boolean;
  max_price?: number;
  avoid_night?: boolean;
  sort?: 'price' | 'deal';
}
export const fetchAnywhere = (p: AnywhereParams) => call<AnywhereResponse>('GET', `/anywhere${qs({ ...p })}`);

export interface CalendarParams {
  origin: string;
  destination: string;
  month: string;
  one_way?: boolean;
  min_days?: number;
  max_days?: number;
  direct?: boolean;
}
export const fetchCalendar = (p: CalendarParams) =>
  call<CalendarResponse>('GET', `/calendar${qs({ ...p, one_way: p.one_way ? 'true' : 'false' })}`);

export interface FlightDealsParams {
  origins?: string[];
  min_score?: number;
  one_way?: boolean;
  max_price?: number;
  direct?: boolean;
  avoid_night?: boolean;
}
export const fetchFlightDeals = (p: FlightDealsParams) =>
  call<FlightFare[]>('GET', `/deals${qs({ ...p, one_way: p.one_way === undefined ? undefined : String(p.one_way) })}`);

export const fetchRouteHistory = (origin: string, destination: string, oneWay: boolean, month?: string) =>
  call<RouteHistory>('GET', `/route${qs({ origin, destination, one_way: oneWay ? 'true' : 'false', month })}`);

export const refreshFlights = () => call<{ started: boolean; message: string }>('POST', '/refresh');
export const fetchWatches = () => call<FlightWatch[]>('GET', '/watches');
export const createWatch = (w: Partial<FlightWatchInput>) => call<FlightWatch>('POST', '/watches', w);
export const updateWatch = (id: string, w: FlightWatchInput) => call<FlightWatch>('PUT', `/watches/${id}`, w);
export const deleteWatch = (id: string) => call<void>('DELETE', `/watches/${id}`);
export const previewWatch = (id: string) => call<FlightFare[]>('GET', `/watches/${id}/preview`);

// --- Formatowanie ---

const dm = new Intl.DateTimeFormat('pl-PL', { day: 'numeric', month: 'short', weekday: 'short' });
export const flightDate = (iso: string) => dm.format(new Date(`${iso}T12:00:00`)).replace('.', '');

export function flightTime(iso: string | null): string | null {
  if (!iso) return null;
  // Godzina lokalna lotniska: bierzemy ją wprost z zapisu ISO, bez przeliczania strefy.
  const m = iso.match(/T(\d{2}):(\d{2})/);
  return m ? `${m[1]}:${m[2]}` : null;
}

export function duration(min: number | null): string | null {
  if (!min) return null;
  const h = Math.floor(min / 60);
  const m = min % 60;
  return h ? `${h} h${m ? ` ${m} min` : ''}` : `${m} min`;
}

export const zl = (v: number) => `${Math.round(v).toLocaleString('pl-PL')} zł`;

/** Klasa koloru dla poziomu okazji. */
export function dealTone(deal: FlightDeal | null): 'great' | 'good' | 'normal' | 'bad' | 'none' {
  if (!deal || deal.score === null) return 'none';
  if (deal.score >= 74) return 'great';
  if (deal.score >= 62) return 'good';
  if (deal.score >= 44) return 'normal';
  return 'bad';
}

export function monthLabel(ym: string): string {
  const [y, m] = ym.split('-').map(Number);
  return new Intl.DateTimeFormat('pl-PL', { month: 'long', year: 'numeric' }).format(new Date(y, m - 1, 15));
}

export function shiftMonth(ym: string, delta: number): string {
  const [y, m] = ym.split('-').map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}

export function isoDay(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
}

/** Jak stara jest cena: Aviasales trzyma ceny z wyszukiwań do ok. 7 dni. */
export function priceAge(foundOn: string | null): { label: string; stale: boolean } | null {
  if (!foundOn) return null;
  const days = Math.round((Date.now() - new Date(`${foundOn}T12:00:00`).getTime()) / 86_400_000);
  const label = days <= 0 ? 'cena z dziś' : days === 1 ? 'cena z wczoraj' : `cena sprzed ${days} dni`;
  return { label, stale: days > 3 };
}
