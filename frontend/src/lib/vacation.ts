import type { OfferResponse, VacationPrefs } from '@/types/api';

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
  return res.status === 204 ? (undefined as T) : res.json();
}

/* ---------------- optymalizator urlopu ---------------- */

export const VOIVODESHIPS = [
  'dolnośląskie', 'kujawsko-pomorskie', 'lubelskie', 'lubuskie', 'łódzkie', 'małopolskie', 'mazowieckie', 'opolskie',
  'podkarpackie', 'podlaskie', 'pomorskie', 'śląskie', 'świętokrzyskie', 'warmińsko-mazurskie', 'wielkopolskie', 'zachodniopomorskie',
];

export const DEFAULT_VACATION: VacationPrefs = {
  leave_days: 5,
  voivodeship: null,
  workdays: [0, 1, 2, 3, 4],
  extra_days_off: [],
  holidays_off: true,
  school_only: false,
  buffer_after_return: false,
  work_end: null,
};

export const WEEKDAYS = ['Pn', 'Wt', 'Śr', 'Cz', 'Pt', 'Sb', 'Nd'];

export interface VacationQuery extends VacationPrefs {
  date_from?: string | null;
  date_to?: string | null;
  nights_min: number;
  nights_max: number;
  countries: string[];
  departure_cities: string[];
  meal_types: string[];
  adults?: number | null;
  children?: number | null;
  price_max_pp?: number | null;
  stars_min?: number | null;
  sort: 'ratio' | 'rest' | 'price' | 'leave';
  window_sort: 'ratio' | 'length';
  limit?: number;
  save?: boolean;
  window_start?: string | null;
  window_end?: string | null;
}

export interface VacationWindow {
  start: string;
  end: string;
  days_off: number;
  leave_days: number;
  ratio: number;
  holidays: string[];
  offers_count: number;
  cheapest_pp: string | null;
  cheapest_offer_id: string | null;
}

export interface TripFit {
  leave_days: number;
  leave_dates: string[];
  block_start: string;
  block_end: string;
  days_off: number;
  rest_days: number;
  ratio: number;
  rest_per_leave: number;
  holidays: string[];
  school_ok: boolean;
  school_breaks: string[];
  flight_times_known: boolean;
  notes: string[];
}

export interface VacationPlan {
  windows: VacationWindow[];
  offers: { offer: OfferResponse; fit: TripFit }[];
  offers_considered: number;
  offers_fitting: number;
  truncated: boolean;
  date_from: string;
  date_to: string;
  notes: string[];
}

export const fetchVacationPlan = (q: VacationQuery) => send<VacationPlan>('POST', '/vacation/plan', q);

/* ---------------- wklej link i obserwuj ---------------- */

export interface LinkPricePoint {
  checked_at: string;
  price_per_person: string;
  available: boolean;
  source: 'import' | 'page';
}

export interface LinkWatch {
  id: string;
  url: string;
  provider: string;
  status: 'matched' | 'hotel' | 'pending' | 'gone' | 'failed';
  status_label: string;
  match_kind: 'exact' | 'same_trip' | 'same_hotel' | 'page' | 'page_hint' | null;
  offer: OfferResponse | null;
  title: string | null;
  hotel_name: string | null;
  country: string | null;
  departure_date: string | null;
  nights: number | null;
  departure_city: string | null;
  adults: number | null;
  children: number | null;
  first_price_per_person: string | null;
  last_price_per_person: string | null;
  min_price_per_person: string | null;
  target_price_per_person: string | null;
  change_pct: number | null;
  last_checked_at: string | null;
  last_error: string | null;
  created_at: string;
  prices: LinkPricePoint[];
  parsed: Record<string, unknown>;
}

export const fetchLinkWatches = () => send<LinkWatch[]>('GET', '/links');
export const addLinkWatch = (url: string, target_pp?: number | null) =>
  send<LinkWatch & { created: boolean }>('POST', '/links', { url, target_pp: target_pp ?? null });
export const checkLinkWatch = (id: string) => send<LinkWatch>('POST', `/links/${id}/check`);
export const deleteLinkWatch = (id: string) => send<void>('DELETE', `/links/${id}`);

/** "2027-05-01" + n dni, bez stref czasowych. */
export function addDaysIso(iso: string, n: number): string {
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, d + n)).toISOString().slice(0, 10);
}

/** "1 dzień", "2 dni", "5 dni" */
export function daysLabel(n: number): string {
  const v = Math.round(n * 10) / 10;
  const txt = String(v).replace('.', ',');
  return v === 1 ? '1 dzień' : `${txt} dni`;
}
