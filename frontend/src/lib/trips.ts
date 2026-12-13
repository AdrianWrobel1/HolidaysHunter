// API i typy dla funkcji wyjazdowych: „jadę gdziekolwiek”, lot + hotel kontra pakiet,
// ryzyka, sprawdzenie hotelu, kupione wycieczki, raport tygodniowy, plan wyjazdu.

const BASE = '/api/trips';

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    credentials: 'same-origin',
    cache: 'no-store',
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json', ...(init?.headers || {}) } : init?.headers,
  });
  if (res.status === 401 && typeof window !== 'undefined' && window.location.pathname !== '/login') {
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : `Błąd ${res.status}`);
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

// --- typy ---------------------------------------------------------------------------------

export interface RiskItem {
  code: string;
  kind: 'season' | 'heat' | 'safety';
  severity: 1 | 2 | 3;
  severity_label: string;
  title: string;
  detail: string;
}

export interface MszStatus {
  url: string;
  odyseusz_url: string;
  level: number | null;
  label: string;
  detail: string;
  checked_on?: string;
  stale: boolean;
}

export interface RiskAssessment {
  country: string;
  region: string | null;
  items: RiskItem[];
  worst: number;
  msz: MszStatus;
}

export interface DiyFare {
  origin: string;
  destination: string;
  depart_date: string;
  return_date: string | null;
  price_pp: number;
  transfers: number;
  airline: string | null;
  found_on: string | null;
  booking_url: string | null;
  exact_dates: boolean;
}

export interface DiySettings {
  transfer_pp: number;
  luggage_pp: number;
  meals_pp_day: number;
  fare_max_age_days: number;
}

export interface DiyCompare {
  status: 'ok' | 'no_fare' | 'no_route';
  message?: string;
  persons: number;
  nights: number;
  package_pp: number;
  assumptions: DiySettings;
  hotel_links: { booking: string; google_hotels: string };
  hotel_price_note: string;
  fare?: DiyFare;
  package_total?: number;
  flight_total?: number;
  extras_total?: number;
  hotel_budget_total?: number;
  hotel_budget_per_night?: number;
  flight_share_pct?: number | null;
  verdict?: 'package' | 'diy_possible' | 'diy_likely';
  verdict_text?: string;
  notes?: string[];
}

export interface AnywhereRequest {
  budget: number;
  budget_basis: 'total' | 'per_person';
  date_from: string;
  date_to: string;
  nights_min: number;
  nights_max: number;
  adults?: number;
  children?: number;
  airports?: string[];
  include_flights: boolean;
}

export interface AnywhereOption {
  kind: 'package' | 'flight_hotel';
  score: number;
  country: string;
  title: string;
  place: string;
  total: number;
  per_person: number;
  reasons: string[];
  watch_out: string[];
  risk: RiskAssessment | null;
  // pakiet
  offer_id?: string;
  provider?: string;
  hotel_stars?: number | null;
  hotel_rating?: number | null;
  departure_city?: string;
  meal_type?: string;
  deal_score?: number | null;
  image_url?: string | null;
  diy?: DiyCompare;
  // lot + hotel
  fare?: DiyFare;
  hotel_budget_per_night?: number;
  hotel_budget_total?: number;
  hotel_links?: { booking: string; google_hotels: string };
  total_note?: string;
  // wspólne
  departure_date: string;
  return_date: string | null;
  nights: number;
  approx_max_temp_c: number | null;
}

export interface AnywhereResponse {
  persons: number;
  budget_total: number;
  summary: string;
  options: AnywhereOption[];
  more: AnywhereOption[];
  notes: string[];
  candidates: { packages: number; hotels: number; options: number };
}

export interface HotelLink {
  key: string;
  group: 'opinie' | 'zdjecia' | 'plaza';
  label: string;
  url: string;
}

export interface HotelNote {
  name: string;
  country: string;
  rating: number | null;
  note: string;
  tags: string[];
  checked: Record<string, boolean>;
  updated_at?: string;
}

export interface PurchaseStatus {
  offer_id: string;
  bought_at: string;
  paid_pp: number;
  paid_total: number | null;
  persons: number;
  booking_ref: string | null;
  note: string | null;
  provider: string;
  hotel_name: string;
  country: string;
  region: string | null;
  departure_date: string | null;
  return_date: string | null;
  duration_nights: number | null;
  departure_city: string;
  offer_url: string | null;
  lowest_seen_pp: number | null;
  current_pp: number | null;
  current_available: boolean;
  elsewhere: { offer_id: string; provider: string; price_pp: number; departure_city: string; offer_url: string | null } | null;
  best_now_pp: number | null;
  saving_pp: number;
  saving_total: number;
  departed: boolean;
  tips: string[];
}

export interface WeeklySettings {
  enabled: boolean;
  weekday: number;
  hour: number;
  max_items: number;
  last_sent_at: string | null;
}

export interface ItineraryDay {
  day: number;
  date: string;
  title: string;
  plan: string[];
}

export interface Itinerary {
  days: ItineraryDay[];
  excursions: { name: string; why: string; tip?: string; source: string }[];
  packing: { category: string; items: string[] }[];
  tips: string[];
  source: 'gemini' | 'rules';
  gemini_configured: boolean;
  warning: string | null;
  approx_max_temp_c: number | null;
  note: string;
  cached: boolean;
}

export type Pace = 'relaks' | 'zrownowazony' | 'aktywny';

// --- wywołania -------------------------------------------------------------------------------

export const goAnywhere = (body: AnywhereRequest) =>
  req<AnywhereResponse>('/anywhere', { method: 'POST', body: JSON.stringify(body) });

export const fetchDiy = (offerId: string) => req<DiyCompare>(`/diy/${offerId}`);
export const fetchDiySettings = () => req<DiySettings>('/diy-settings');
export const saveDiySettings = (body: DiySettings) =>
  req<DiySettings>('/diy-settings', { method: 'PUT', body: JSON.stringify(body) });

export const fetchOfferRisk = (offerId: string) => req<RiskAssessment>(`/risk/${offerId}`);
export const saveRiskNote = (country: string, level: number, note: string) =>
  req(`/risk-notes/${encodeURIComponent(country)}`, { method: 'PUT', body: JSON.stringify({ country, level, note }) });
export const deleteRiskNote = (country: string) =>
  req(`/risk-notes/${encodeURIComponent(country)}`, { method: 'DELETE' });

export function fetchHotelCheck(p: { name: string; country: string; region?: string | null; city?: string | null }) {
  const q = new URLSearchParams({ name: p.name, country: p.country });
  if (p.region) q.set('region', p.region);
  if (p.city) q.set('city', p.city);
  return req<{ links: HotelLink[]; note: HotelNote | null }>(`/hotel-check?${q}`);
}
export const saveHotelNote = (note: Omit<HotelNote, 'updated_at'>) =>
  req<HotelNote | null>('/hotel-notes', { method: 'PUT', body: JSON.stringify(note) });

export const fetchPurchases = () => req<PurchaseStatus[]>('/purchases');
export const addPurchase = (body: { offer_id: string; paid_pp?: number; persons?: number; booking_ref?: string }) =>
  req<PurchaseStatus>('/purchases', { method: 'POST', body: JSON.stringify(body) });
export const removePurchase = (offerId: string) => req<void>(`/purchases/${offerId}`, { method: 'DELETE' });

export const fetchWeeklySettings = () => req<WeeklySettings>('/weekly/settings');
export const saveWeeklySettings = (body: WeeklySettings) =>
  req<WeeklySettings>('/weekly/settings', { method: 'PUT', body: JSON.stringify(body) });
export const previewWeekly = () => req<{ text: string }>('/weekly/preview');
export const sendWeekly = () => req<{ sent: boolean; reason: string | null }>('/weekly/send', { method: 'POST' });

export const planItinerary = (offerId: string, body: { pace: Pace; child_ages?: number[]; interests?: string[]; refresh?: boolean }) =>
  req<Itinerary>(`/itinerary/${offerId}`, { method: 'POST', body: JSON.stringify(body) });

export const zl = (n: number | null | undefined) =>
  n === null || n === undefined ? '–' : `${Math.round(n).toLocaleString('pl-PL')} zł`;

// --- odliczanie i lista „przed wyjazdem” ---------------------------------------------------------

export type ChecklistStatus = 'done' | 'overdue' | 'soon' | 'later';

export interface ChecklistItem {
  id: string;
  group: string;
  group_label: string;
  title: string;
  detail: string;
  due_date: string;
  days_before: number;
  status: ChecklistStatus;
  done: boolean;
  /** Zrobione automatycznie (np. dowód wystarczy, EKUZ tu nie działa). */
  auto: boolean;
  warning: boolean;
  link: string | null;
  link_label: string | null;
  extra?: Record<string, unknown>;
}

export interface TripChecklist {
  offer_id: string;
  hotel_name: string;
  country: string;
  departure_date: string | null;
  return_date: string | null;
  days_left: number | null;
  countdown: string;
  done: number;
  total: number;
  next: ChecklistItem | null;
  warnings: number;
  items: ChecklistItem[];
  rules_checked: string;
  msz_url: string;
}

export interface TravelDocument {
  person: string;
  kind: 'passport' | 'id_card';
  expires_on: string;
}

export const fetchChecklists = () => req<TripChecklist[]>('/checklists');
export const tickChecklist = (offerId: string, itemId: string, done: boolean) =>
  req<TripChecklist>(`/purchases/${offerId}/checklist/${itemId}`, { method: 'PUT', body: JSON.stringify({ done }) });
export const fetchDocuments = () => req<{ documents: TravelDocument[] }>('/documents');
export const saveDocuments = (documents: TravelDocument[]) =>
  req<{ documents: TravelDocument[] }>('/documents', { method: 'PUT', body: JSON.stringify({ documents }) });
