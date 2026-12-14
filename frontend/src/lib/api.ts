import type {
  AlertSettings,
  BestTimeResponse,
  CompareResponse,
  DealDetailResponse,
  DealOffer,
  ForMeResponse,
  UserPreferences,
  Blacklist,
  CalendarResponse,
  HotelResponse,
  WatchedHotelStatus,
  ImportOptions,
  ImportSettings,
  ReviewsResponse,
  RetentionRun,
  SettingsStatus,
  StorageReport,
  TripCostResponse,
  TripCostSettings,
  WatchlistItem,
  WeatherResponse,
  OfferConditionEvent,
  OfferSavings,
  PlanB,
  VerifyOfferResponse,
  WhyNoAlert,
  SearchProfilesResponse,
} from '@/types/api';
import type { MapFlightsResponse, MapRegionDetail, MapResponse } from '@/lib/dealMap';
import type { HotelRankingResponse, HotelScoreResponse } from '@/lib/hotelRanking';
import {
  AlertsListResponse,
  DuplicateCheckResponse,
  FilterOptionsResponse,
  MultiOfferCompareReport,
  OfferAnalysisReport,
  OfferDetailResponse,
  OfferQueryParams,
  OffersListResponse,
  PriceHistoryResponse,
  SeasonalAnalyticsResponse,
  SeasonalQueryParams,
  SessionResponse,
  TravelProfile,
  TravelProfileCreate,
  TravelProfileUpdate,
  WorkspaceItemResponse,
} from '@/types/api';

// Always same-origin: src/app/api/[...path]/route.ts forwards to BACKEND_URL
// at runtime, so no backend address is baked into the build.
const API_BASE_URL = '/api';

/** fetch() for the backend API; on 401 sends the user to the login page. */
async function apiFetch(input: string, init?: RequestInit): Promise<Response> {
  const res = await fetch(input, { credentials: 'same-origin', ...init });
  if (res.status === 401 && typeof window !== 'undefined' && window.location.pathname !== '/login') {
    const next = encodeURIComponent(window.location.pathname + window.location.search);
    window.location.href = `/login?next=${next}`;
  }
  return res;
}

export async function login(password: string): Promise<void> {
  const res = await fetch(`${API_BASE_URL}/auth/login`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    credentials: 'same-origin',
    body: JSON.stringify({ password }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || 'Nie udało się zalogować.');
  }
}

export async function logout(): Promise<void> {
  await fetch(`${API_BASE_URL}/auth/logout`, { method: 'POST', credentials: 'same-origin' });
}

export async function fetchOffers(params: OfferQueryParams = {}): Promise<OffersListResponse> {
  const urlParams = new URLSearchParams();
  
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      if (Array.isArray(value)) {
        value.forEach((v) => {
          if (v !== undefined && v !== null && v !== '') {
            urlParams.append(key, String(v));
          }
        });
      } else {
        urlParams.append(key, String(value));
      }
    }
  });

  const res = await apiFetch(`${API_BASE_URL}/offers?${urlParams.toString()}`, {
    cache: 'no-store',
  });

  if (!res.ok) {
    throw new Error(`Failed to fetch offers: ${res.statusText}`);
  }

  return res.json();
}

export async function fetchFilterOptions(): Promise<FilterOptionsResponse> {
  const res = await apiFetch(`${API_BASE_URL}/offers/filters`, {
    cache: 'no-store',
  });

  if (!res.ok) {
    throw new Error(`Failed to fetch filter options: ${res.statusText}`);
  }

  return res.json();
}

export async function fetchOfferDetail(id: string): Promise<OfferDetailResponse> {
  const res = await apiFetch(`${API_BASE_URL}/offers/${id}`, {
    cache: 'no-store',
  });

  if (!res.ok) {
    throw new Error(`Failed to fetch offer details: ${res.statusText}`);
  }

  return res.json();
}

export async function fetchPriceHistory(id: string): Promise<PriceHistoryResponse[]> {
  const res = await apiFetch(`${API_BASE_URL}/offers/${id}/price-history`, {
    cache: 'no-store',
  });

  if (!res.ok) {
    throw new Error(`Failed to fetch price history: ${res.statusText}`);
  }

  return res.json();
}

export async function fetchTravelProfiles(activeOnly = true): Promise<TravelProfile[]> {
  const res = await apiFetch(`${API_BASE_URL}/profiles?active_only=${activeOnly}`, {
    cache: 'no-store',
  });

  if (!res.ok) {
    throw new Error(`Failed to fetch profiles: ${res.statusText}`);
  }

  return res.json();
}

export async function fetchLiveOffers(params: OfferQueryParams = {}): Promise<{ status: string; message: string; imported_providers: string[]; count?: number }> {
  const urlParams = new URLSearchParams();
  
  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      if (Array.isArray(value)) {
        value.forEach((v) => {
          if (v !== undefined && v !== null && v !== '') {
            urlParams.append(key, String(v));
          }
        });
      } else {
        urlParams.append(key, String(value));
      }
    }
  });

  const res = await apiFetch(`${API_BASE_URL}/offers/fetch-live?${urlParams.toString()}`, {
    method: 'POST',
    cache: 'no-store',
  });

  if (!res.ok) {
    throw new Error(`Failed to fetch live offers: ${res.statusText}`);
  }

  return res.json();
}

export async function createTravelProfile(data: TravelProfileCreate): Promise<TravelProfile> {
  const res = await apiFetch(`${API_BASE_URL}/profiles`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });

  if (!res.ok) {
    throw new Error(`Failed to create profile: ${res.statusText}`);
  }

  return res.json();
}

export async function updateTravelProfile(id: string, data: TravelProfileUpdate): Promise<TravelProfile> {
  const res = await apiFetch(`${API_BASE_URL}/profiles/${id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });

  if (!res.ok) {
    throw new Error(`Failed to update profile: ${res.statusText}`);
  }

  return res.json();
}

export async function deleteTravelProfile(id: string): Promise<void> {
  const res = await apiFetch(`${API_BASE_URL}/profiles/${id}`, {
    method: 'DELETE',
  });

  if (!res.ok) {
    throw new Error(`Failed to delete profile: ${res.statusText}`);
  }
}

export async function fetchAlerts(unreadOnly = false): Promise<AlertsListResponse> {
  const res = await apiFetch(`${API_BASE_URL}/alerts?unread_only=${unreadOnly}`, {
    cache: 'no-store',
  });

  if (!res.ok) {
    throw new Error(`Failed to fetch alerts: ${res.statusText}`);
  }

  return res.json();
}

export async function markAlertRead(id: string): Promise<void> {
  const res = await apiFetch(`${API_BASE_URL}/alerts/${id}/read`, {
    method: 'PATCH',
  });

  if (!res.ok) {
    throw new Error(`Failed to mark alert as read: ${res.statusText}`);
  }
}

export async function markAllAlertsRead(): Promise<void> {
  const res = await apiFetch(`${API_BASE_URL}/alerts/read-all`, {
    method: 'POST',
  });

  if (!res.ok) {
    throw new Error(`Failed to mark all alerts as read: ${res.statusText}`);
  }
}

export async function fetchTelegramStatus(): Promise<{ enabled: boolean; configured: boolean }> {
  const res = await apiFetch(`${API_BASE_URL}/alerts/telegram/status`, {
    cache: 'no-store',
  });

  if (!res.ok) {
    return { enabled: true, configured: false };
  }

  return res.json();
}

export async function toggleTelegramNotifications(enabled: boolean): Promise<{ enabled: boolean; message: string }> {
  const res = await apiFetch(`${API_BASE_URL}/alerts/telegram/toggle?enabled=${enabled}`, {
    method: 'POST',
  });

  if (!res.ok) {
    throw new Error(`Failed to toggle Telegram notifications: ${res.statusText}`);
  }

  return res.json();
}

export async function fetchSeasonalTrends(country?: string, region?: string): Promise<Array<{
  country: string;
  region: string;
  month: number;
  month_name: string;
  season: string;
  avg_price: number;
  min_price: number;
  max_price: number;
  offer_count: number;
}>> {
  const params = new URLSearchParams();
  if (country) params.append('country', country);
  if (region) params.append('region', region);

  const queryString = params.toString() ? `?${params.toString()}` : '';
  const res = await apiFetch(`${API_BASE_URL}/offers/seasonal-trends${queryString}`, {
    cache: 'no-store',
  });

  if (!res.ok) {
    throw new Error(`Failed to fetch seasonal trends: ${res.statusText}`);
  }

  return res.json();
}

export async function deleteOffer(id: string): Promise<void> {
  const res = await apiFetch(`${API_BASE_URL}/offers/${id}`, {
    method: 'DELETE',
  });

  if (!res.ok) {
    throw new Error(`Failed to delete offer: ${res.statusText}`);
  }
}

export async function clearAllOffers(): Promise<{ count: number; message: string }> {
  const res = await apiFetch(`${API_BASE_URL}/offers/clear-all?confirm=USUN-WSZYSTKO`, {
    method: 'DELETE',
  });

  if (!res.ok) {
    throw new Error(`Failed to clear all offers: ${res.statusText}`);
  }

  return res.json();
}

export async function analyzeOffer(url: string): Promise<OfferAnalysisReport> {
  const res = await apiFetch(`${API_BASE_URL}/admin/analyze-offer`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ url }),
  });

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({ detail: 'Nie udało się wykonać analizy oferty.' }));
    throw new Error(errorData.detail || 'Błąd podczas analizy oferty.');
  }

  return res.json();
}

export async function fetchWorkspaceSessions(): Promise<SessionResponse[]> {
  const res = await apiFetch(`${API_BASE_URL}/admin/workspace/sessions`, {
    cache: 'no-store',
  });
  if (!res.ok) {
    throw new Error(`Failed to fetch workspace sessions: ${res.statusText}`);
  }
  return res.json();
}

export async function createWorkspaceSession(name: string, description?: string): Promise<SessionResponse> {
  const res = await apiFetch(`${API_BASE_URL}/admin/workspace/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, description }),
  });
  if (!res.ok) {
    throw new Error(`Failed to create session: ${res.statusText}`);
  }
  return res.json();
}

export async function fetchWorkspaceItems(session_id: string): Promise<WorkspaceItemResponse[]> {
  const res = await apiFetch(`${API_BASE_URL}/admin/workspace/items?session_id=${encodeURIComponent(session_id)}`, {
    cache: 'no-store',
  });
  if (!res.ok) {
    throw new Error(`Failed to fetch session items: ${res.statusText}`);
  }
  return res.json();
}

export async function addWorkspaceItem(
  session_id: string,
  offer_url: string,
  tags?: string[],
  notes?: string[],
  force = false
): Promise<{ success: boolean; item?: WorkspaceItemResponse; duplicate?: DuplicateCheckResponse }> {
  const res = await apiFetch(`${API_BASE_URL}/admin/workspace/items`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id, offer_url, tags: tags || ['Observe'], notes: notes || [], force }),
  });

  if (res.status === 409) {
    const duplicateData = await res.json();
    return { success: false, duplicate: duplicateData };
  }

  if (!res.ok) {
    const errorData = await res.json().catch(() => ({ detail: 'Failed to add workspace item' }));
    throw new Error(errorData.detail || 'Nie udało się dodać oferty do workspace.');
  }

  const item = await res.json();
  return { success: true, item };
}

export async function updateWorkspaceItem(
  item_id: string,
  data: { is_pinned?: boolean; tags?: string[]; notes?: string[] }
): Promise<WorkspaceItemResponse> {
  const res = await apiFetch(`${API_BASE_URL}/admin/workspace/items/${item_id}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  });
  if (!res.ok) {
    throw new Error(`Failed to update workspace item: ${res.statusText}`);
  }
  return res.json();
}

export async function deleteWorkspaceItem(item_id: string): Promise<void> {
  const res = await apiFetch(`${API_BASE_URL}/admin/workspace/items/${item_id}`, {
    method: 'DELETE',
  });
  if (!res.ok) {
    throw new Error(`Failed to delete item: ${res.statusText}`);
  }
}

export async function batchDeleteWorkspaceItems(item_ids: string[]): Promise<void> {
  const res = await apiFetch(`${API_BASE_URL}/admin/workspace/items/batch-delete`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ item_ids }),
  });
  if (!res.ok) {
    throw new Error(`Failed to delete items: ${res.statusText}`);
  }
}

export async function batchMoveWorkspaceItems(item_ids: string[], target_session_id: string): Promise<void> {
  const res = await apiFetch(`${API_BASE_URL}/admin/workspace/items/batch-move`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ item_ids, target_session_id }),
  });
  if (!res.ok) {
    throw new Error(`Failed to move items: ${res.statusText}`);
  }
}

export async function reanalyzeWorkspaceItem(item_id: string): Promise<WorkspaceItemResponse> {
  const res = await apiFetch(`${API_BASE_URL}/admin/workspace/items/${item_id}/analyze`, {
    method: 'POST',
  });
  if (!res.ok) {
    throw new Error(`Failed to reanalyze item: ${res.statusText}`);
  }
  return res.json();
}

export async function compareWorkspaceOffers(item_ids: string[]): Promise<MultiOfferCompareReport> {
  const res = await apiFetch(`${API_BASE_URL}/admin/workspace/compare`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ item_ids }),
  });
  if (!res.ok) {
    const errorData = await res.json().catch(() => ({ detail: 'Failed to compare offers' }));
    throw new Error(errorData.detail || 'Błąd podczas porównywania ofert.');
  }
  return res.json();
}

export async function fetchSeasonalAnalytics(params: SeasonalQueryParams = {}): Promise<SeasonalAnalyticsResponse> {
  const urlParams = new URLSearchParams();

  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      if (Array.isArray(value)) {
        value.forEach((v) => {
          if (v !== undefined && v !== null && v !== '') {
            urlParams.append(key, String(v));
          }
        });
      } else {
        urlParams.append(key, String(value));
      }
    }
  });

  const res = await apiFetch(`${API_BASE_URL}/offers/seasonal-analytics?${urlParams.toString()}`, {
    cache: 'no-store',
  });

  if (!res.ok) {
    throw new Error(`Failed to fetch seasonal analytics: ${res.statusText}`);
  }

  return res.json();
}

export async function createSeasonalWorkspaceSession(params: SeasonalQueryParams = {}): Promise<{ status: string; session_id: string; session_name: string; offers_added: number; message: string }> {
  const urlParams = new URLSearchParams();

  Object.entries(params).forEach(([key, value]) => {
    if (value !== undefined && value !== null && value !== '') {
      if (Array.isArray(value)) {
        value.forEach((v) => {
          if (v !== undefined && v !== null && v !== '') {
            urlParams.append(key, String(v));
          }
        });
      } else {
        urlParams.append(key, String(value));
      }
    }
  });

  const res = await apiFetch(`${API_BASE_URL}/offers/seasonal-workspace?${urlParams.toString()}`, {
    method: 'POST',
    cache: 'no-store',
  });

  if (!res.ok) {
    throw new Error(`Failed to create seasonal workspace session: ${res.statusText}`);
  }

  return res.json();
}


// --- Nowe API: okazje, wzbogacenia, obserwowane oferty, ustawienia ---

function toSearch(params: Record<string, unknown>): string {
  const sp = new URLSearchParams();
  Object.entries(params).forEach(([k, v]) => {
    if (v === undefined || v === null || v === '') return;
    if (Array.isArray(v)) v.forEach((x) => x !== undefined && x !== null && x !== '' && sp.append(k, String(x)));
    else sp.append(k, String(v));
  });
  const qs = sp.toString();
  return qs ? `?${qs}` : '';
}

export async function getJson<T>(path: string): Promise<T> {
  const res = await apiFetch(`${API_BASE_URL}${path}`, { cache: 'no-store' });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(typeof body.detail === 'string' ? body.detail : `Błąd serwera (${res.status})`);
  }
  return res.json();
}

export async function sendJson<T>(method: string, path: string, body?: unknown): Promise<T> {
  const res = await apiFetch(`${API_BASE_URL}${path}`, {
    method,
    headers: body === undefined ? undefined : { 'Content-Type': 'application/json' },
    body: body === undefined ? undefined : JSON.stringify(body),
  });
  if (!res.ok) {
    const data = await res.json().catch(() => ({}));
    throw new Error(typeof data.detail === 'string' ? data.detail : `Błąd serwera (${res.status})`);
  }
  return res.status === 204 ? (undefined as T) : res.json();
}

export const fetchDealDetail = (id: string) => getJson<DealDetailResponse>(`/deals/offer/${id}`);
export const fetchOfferWeather = (id: string) => getJson<WeatherResponse>(`/offers/${id}/weather`);
export const fetchOfferTripCost = (id: string) => getJson<TripCostResponse>(`/offers/${id}/trip-cost`);
export const fetchOfferReviews = (id: string) => getJson<ReviewsResponse>(`/offers/${id}/reviews`);
export const fetchCompare = (ids: string[]) => getJson<CompareResponse>(`/compare${toSearch({ ids })}`);

export interface TopDealsParams {
  country?: string;
  departure_city?: string;
  adults?: number;
  min_score?: number;
  limit?: number;
}
export const fetchTopDeals = (p: TopDealsParams = {}) => getJson<DealOffer[]>(`/deals/top${toSearch({ ...p })}`);

export interface LastMinuteParams {
  days?: number;
  departure_city?: string;
  country?: string;
  adults?: number;
  children?: number;
  max_price_per_person?: number;
  min_nights?: number;
  max_nights?: number;
  min_stars?: number;
  meal_type?: string;
  limit?: number;
}
export const fetchLastMinute = (p: LastMinuteParams = {}) => getJson<DealOffer[]>(`/deals/last-minute${toSearch({ ...p })}`);

export const fetchBestTime = (p: { country: string; month?: number; adults?: number; meal_type?: string; departure_date?: string }) =>
  getJson<BestTimeResponse>(`/deals/best-time${toSearch(p)}`);
export const rescoreDeals = () => sendJson<{ rescored: number; countries: string[] }>('POST', '/deals/rescore');

export const fetchWatchlist = () => getJson<WatchlistItem[]>('/watchlist');
export const watchOffer = (id: string) => sendJson<{ watched: boolean }>('POST', `/watchlist/${id}`);
export const unwatchOffer = (id: string) => sendJson<void>('DELETE', `/watchlist/${id}`);

// Zaufanie do ceny: ponowne sprawdzenie u biura, zmiany warunków, plan B, „dlaczego brak alertu”
export const verifyOffer = (id: string) => sendJson<VerifyOfferResponse>('POST', `/offers/${id}/verify`);
export const fetchOfferChanges = (id: string) => getJson<OfferConditionEvent[]>(`/offers/${id}/changes`);
export const fetchPlanB = (id: string) => getJson<PlanB>(`/offers/${id}/plan-b`);
export const fetchOfferSavings = (id: string) => getJson<OfferSavings>(`/offers/${id}/savings`);
export const fetchWhyNoAlert = (profileId: string) => getJson<WhyNoAlert>(`/profiles/${profileId}/why-no-alert`);

export const fetchImportSettings = () => getJson<ImportSettings>('/settings/import');
export const saveImportSettings = (s: ImportSettings) => sendJson<ImportSettings>('PUT', '/settings/import', s);
export const fetchImportOptions = () => getJson<ImportOptions>('/settings/import/options');
export const runImportNow = () => sendJson<{ started: boolean; message: string }>('POST', '/settings/import/run');
export const fetchAlertSettings = () => getJson<AlertSettings>('/settings/alerts');
export const saveAlertSettings = (s: AlertSettings) => sendJson<AlertSettings>('PUT', '/settings/alerts', s);
export const fetchSettingsStatus = () => getJson<SettingsStatus>('/settings/status');
export const fetchStorage = () => getJson<StorageReport>('/settings/storage');
export const runStorageCleanup = (dryRun: boolean) =>
  sendJson<RetentionRun>('POST', `/settings/storage/cleanup?dry_run=${dryRun}`);
export const fetchPreferences = () => getJson<UserPreferences>('/settings/preferences');
export const savePreferences = (p: UserPreferences) => sendJson<UserPreferences>('PUT', '/settings/preferences', p);
export const fetchDealsForMe = (limit = 60) => getJson<ForMeResponse>(`/deals/for-me${toSearch({ limit })}`);
export const fetchTripCostSettings = () => getJson<TripCostSettings>('/trip-cost/settings');
export const saveTripCostSettings = (s: TripCostSettings) => sendJson<TripCostSettings>('PUT', '/trip-cost/settings', s);

export const fetchBlacklist = () => getJson<Blacklist>('/settings/blacklist');
export const saveBlacklist = (b: Blacklist) => sendJson<Blacklist>('PUT', '/settings/blacklist', b);
export const addToBlacklist = (kind: 'country' | 'region' | 'hotel' | 'provider' | 'offer', value: string, country?: string) =>
  sendJson<Blacklist>('POST', '/settings/blacklist/add', { kind, value, country });
export const fetchBackInStock = () => getJson<Record<string, string>>('/offers-back');
export const fetchHotel = (name: string, country: string, party?: { adults?: number; children?: number }) =>
  getJson<HotelResponse>(`/hotels${toSearch({ name, country, ...party })}`);
export const fetchWatchedHotels = () => getJson<WatchedHotelStatus[]>('/hotels/watched');
export const watchHotel = (name: string, country: string, target_pp?: number | null) =>
  sendJson<WatchedHotelStatus[]>('POST', '/hotels/watched', { name, country, target_pp: target_pp ?? null });
export const unwatchHotel = (name: string, country: string) => sendJson<void>('DELETE', `/hotels/watched${toSearch({ name, country })}`);

export interface CalendarParams {
  country?: string[];
  departure_city?: string[];
  meal_type?: string[];
  date_from?: string;
  date_to?: string;
  nights_min?: number;
  nights_max?: number;
  stars_min?: number;
  rating_min?: number;
  adults?: number;
  children?: number;
  price_max?: number;
}
export const fetchCalendar = (p: CalendarParams) => getJson<CalendarResponse>(`/calendar${toSearch({ ...p })}`);

// --- profile wyszukiwania ("dla kogo szukam"); aktywny profil = ciasteczko hh_profile ---
export const fetchSearchProfiles = () => getJson<SearchProfilesResponse>('/search-profiles');
export const createSearchProfile = (body: { name: string; emoji?: string | null; telegram_chat_id?: string | null; copy_from?: string | null }) =>
  sendJson<SearchProfilesResponse>('POST', '/search-profiles', body);
export const updateSearchProfile = (id: string, body: { name?: string; emoji?: string | null; telegram_chat_id?: string | null }) =>
  sendJson<SearchProfilesResponse>('PATCH', `/search-profiles/${encodeURIComponent(id)}`, body);
export const deleteSearchProfile = (id: string) =>
  sendJson<SearchProfilesResponse>('DELETE', `/search-profiles/${encodeURIComponent(id)}`);
export const activateSearchProfile = (id: string) =>
  sendJson<SearchProfilesResponse>('POST', `/search-profiles/${encodeURIComponent(id)}/activate`);

// --- Mapa okazji ---------------------------------------------------------------------------

export const fetchMapDestinations = (params: URLSearchParams) =>
  getJson<MapResponse>(`/map/destinations?${params.toString()}`);

export const fetchMapRegion = (params: URLSearchParams) =>
  getJson<MapRegionDetail>(`/map/region?${params.toString()}`);

export const fetchMapFlights = (params: URLSearchParams) =>
  getJson<MapFlightsResponse>(`/map/flights?${params.toString()}`);

export const fetchHotelRanking = (params: Record<string, unknown>) =>
  getJson<HotelRankingResponse>(`/hotel-ranking${toSearch(params)}`);

export const fetchHotelScore = (name: string, country: string) =>
  getJson<HotelScoreResponse>(`/hotel-ranking/hotel${toSearch({ name, country })}`);
