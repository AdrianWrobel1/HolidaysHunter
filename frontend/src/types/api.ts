export interface PriceHistoryResponse {
  id: string;
  price_total: string;
  price_per_person: string;
  recorded_at: string;
}

export interface OfferResponse {
  id: string;
  external_id: string;
  provider: 'itaka' | 'tui' | 'rainbow' | 'wakacje_pl' | 'exim' | 'grecos' | 'anex' | string;
  title: string;
  country: string;
  region: string | null;
  city: string | null;
  hotel_name: string;
  hotel_stars: number | null;
  hotel_rating: number | null;
  departure_date: string;
  return_date: string;
  duration_nights: number;
  departure_city: string;
  adults: number;
  children: number;
  /** "" = cena z domyślnej listy biura (2 dorosłych); inaczej cena dla Twojej rodziny, np. "2+2:5,8". */
  party_key?: string;
  /** Wiek dzieci w dniu wyjazdu, tak jak biuro je wyceniło. */
  child_ages?: number[] | null;
  meal_type: string;
  transport_type: string;
  price_total: string;
  price_per_person: string;
  currency: string;
  offer_url: string | null;
  image_url: string | null;
  travel_score: number | null;
  deal_score?: number | null;
  deal_details?: DealDetails | null;
  is_available: boolean;
  /** Kiedy import ostatnio potwierdził tę cenę. */
  last_seen_at?: string | null;
  /** Godziny lotów "HH:MM" (gdy biuro je podaje). */
  outbound_time?: string | null;
  return_time?: string | null;
  /** Jedna nazwa lotniska ("Warszawa - Chopin" -> "Warszawa"). */
  departure_airport?: string | null;
  /** Ile taniej niż zwykle (mediana podobnych ofert); null = za mało danych. */
  value?: OfferValue | null;
  warnings?: OfferWarning[];
  /** Model v2: kupić teraz czy czekać (prognoza 7 dni). */
  forecast?: DealForecast | null;
  /** Ile realnie dni urlopu przy tych godzinach lotów. */
  flight?: { effective_days: number; lost_days: number; per_day_pp: number | null } | null;
  /** available | gone_variant | gone_hotel | departed */
  availability_status?: string | null;
  /** Ostatnie sprawdzenie u biura: confirmed | changed | gone | unverifiable. */
  price_check_status?: PriceCheckStatus | null;
  price_checked_at?: string | null;
  price_check_details?: PriceCheck | null;
  /** Udogodnienia hotelu wg biur (aquapark, brodzik, animacje_dzieci, ...). */
  hotel_tags?: string[] | null;
  /** Metry do najbliższej plaży z OpenStreetMap; null = jeszcze nie zmierzone / brak plaży w 3 km. */
  beach_m?: number | null;
  /** Minuty jazdy z lotniska (OSRM); null = nieznane. */
  transfer_min?: number | null;
}

export type PriceCheckStatus = 'confirmed' | 'changed' | 'gone' | 'unverifiable';

export interface ConditionChange {
  field: string;
  label: string;
  from: string;
  to: string;
  text: string;
}

export interface PriceCheck {
  status: PriceCheckStatus;
  label: string;
  checked_at: string;
  /** import = potwierdził import przed chwilą, recheck = biuro sprawdzone ponownie */
  source: 'import' | 'recheck';
  old_price: number | null;
  new_price: number | null;
  changes: ConditionChange[];
  note: string;
}

export interface PlanBItem {
  id: string;
  kind: 'same_hotel' | 'similar';
  hotel_name: string;
  hotel_stars: number | null;
  hotel_rating: number | null;
  country: string;
  region: string | null;
  provider: string;
  departure_date: string;
  departure_city: string;
  duration_nights: number;
  meal_type: string;
  price_per_person: number;
  price_diff: number;
  deal_score: number | null;
  offer_url: string | null;
  image_url: string | null;
  why: string;
}

export interface PlanB {
  same_hotel: PlanBItem[];
  similar: PlanBItem[];
}

export type SavingKind = 'date' | 'airport' | 'agency' | 'board' | 'upgrade' | 'nights' | 'combo';

export interface SavingOption {
  kind: SavingKind;
  title: string;
  explain: string;
  changes: string[];
  change_words: string[];
  /** Dodatnie = taniej, ujemne = dopłata. */
  saving_per_person: number;
  saving_total: number;
  saving_per_night: number;
  offer: {
    id: string;
    provider: string;
    departure_date: string;
    return_date: string;
    departure_city: string;
    duration_nights: number;
    meal_type: string;
    price_per_person: number;
    price_total: number;
    outbound_time: string | null;
    return_time: string | null;
    offer_url: string | null;
    last_seen_at: string | null;
  };
}

export interface SavingsDay {
  date: string;
  offer_id: string;
  provider: string;
  price_per_person: number;
  diff_per_person: number;
  is_current: boolean;
}

export interface OfferSavings {
  summary: string;
  options: SavingOption[];
  date_strip: SavingsDay[];
  compared: number;
  people: number;
  window_days: number;
  fresh_hours: number;
}

export interface VerifyOfferResponse {
  check: PriceCheck;
  offer: OfferResponse;
  plan_b: PlanB | null;
}

export interface OfferConditionEvent {
  at: string;
  changes: ConditionChange[];
}

export interface WhyNoAlert {
  profile_id: string;
  profile_name: string;
  policy: string;
  min_score: number | null;
  verdict: string;
  steps: { key: string; label: string; count: number }[];
  blockers: { filter: string; extra_offers: number }[];
  held_reasons: { reason: string; count: number }[];
  near_misses: {
    id: string;
    hotel_name: string;
    departure_date: string;
    departure_city: string;
    duration_nights: number;
    price_per_person: number;
    deal_score: number | null;
    missing_points: number | null;
  }[];
  last_alert_at: string | null;
  last_alert: string | null;
  checked_at: string;
}

export interface DealForecast {
  horizon_days: number;
  lead_bucket: string;
  high_season: boolean;
  /** Prawdopodobieństwa w horyzoncie: spadek >3%, bez zmian, wzrost >3%, zniknięcie. */
  p: { drop: number; flat: number; rise: number; gone: number };
  expected_drop_pct: number;
  expected_rise_pct: number;
  n_eff: number;
  data_weight: number;
  confidence: 'high' | 'medium' | 'low';
  recommendation: {
    action: 'buy_now' | 'wait' | 'no_signal';
    label: string;
    why: string;
    expected_cost_of_waiting_pp: number;
    expected_saving_if_drop_pp: number;
    loss_if_gone_pp: number;
  };
}

export interface OfferValue {
  /** % taniej niż zwykle (ujemne = drożej). */
  pct: number;
  /** zł na osobę taniej niż zwykle. */
  amount_pp: number;
  /** Zwykła cena za osobę (mediana podobnych ofert × noce). */
  usual_pp: number;
  comparables: number;
  confidence: string;
  /** Najniższa cena od tylu dni (maks. 90); null = nie najniższa albo brak historii. */
  lowest_days: number | null;
  /** "Zwykle 1 520 zł · najniżej w 90 dni" */
  proof: string;
}

export interface OfferWarning {
  code: 'night_flight' | 'night_return' | 'no_board' | 'board_unknown' | 'low_rating' | 'few_comparables' | 'other_airport' | string;
  label: string;
}

/** Odpowiedzi z kreatora na start (serwer: /api/settings/preferences). */
export interface UserPreferences {
  onboarded: boolean;
  home_airports: string[];
  budget_pp_max: number | null;
  date_from: string | null;
  date_to: string | null;
  nights_min: number | null;
  nights_max: number | null;
  adults: number;
  children: number;
  countries: string[];
  meals: string[];
  stars_min: number | null;
  min_value_pct: number;
  max_price_age_hours: number;
  /** Profil (strona /profil). */
  display_name: string | null;
  /** Wiek dzieci w dniu wyjazdu, tyle pozycji co `children`. */
  child_ages: number[];
  /** Dokładne daty urodzenia dzieci (YYYY-MM-DD); gdy są, ceny rodzinne są dokładne. */
  child_birth_dates: string[];
  /** Pobieraj ceny dla mojej rodziny (ITAKA, Rainbow, TUI). */
  family_pricing: boolean;
  /** Budżet na cały wyjazd dla całej grupy (zł). */
  budget_total_max: number | null;
  /** Także w „Szukaj” pokazuj tylko wyloty z moich lotnisk. */
  airports_strict: boolean;
  weather: WeatherPrefs;
  flights: FlightPrefs;
  tutorial_done: boolean;
  /** Optymalizator urlopu (/urlop). */
  vacation?: VacationPrefs;
}

export interface VacationPrefs {
  leave_days: number;
  voivodeship: string | null;
  /** 0 = poniedziałek … 6 = niedziela */
  workdays: number[];
  extra_days_off: string[];
  holidays_off: boolean;
  school_only: boolean;
  buffer_after_return: boolean;
  work_end: string | null;
}

export interface WeatherPrefs {
  air_min: number;
  air_max: number;
  sea_min: number | null;
  heat_tolerance: 'low' | 'medium' | 'high';
  rain_matters: boolean;
}

export interface FlightPrefs {
  /** "HH:MM": wylot później = pierwszy dzień stracony */
  latest_good_outbound: string;
  /** "HH:MM": powrót wcześniej = ostatni dzień stracony */
  earliest_good_return: string;
  avoid_night_flights: boolean;
  transfer_hours: number;
}

export interface HotelRef {
  name: string;
  country: string;
}

export interface Blacklist {
  countries: string[];
  regions: string[];
  hotels: HotelRef[];
  providers: string[];
  offer_ids: string[];
}

export interface CalendarCell {
  date: string;
  airport: string;
  min_pp: number;
  offer_id: string;
  hotel_name: string | null;
  nights: number | null;
  count: number;
}

export interface CalendarResponse {
  airports: string[];
  dates: string[];
  cells: CalendarCell[];
  offers_considered: number;
  truncated: boolean;
}

export interface HotelSummary {
  name: string;
  country: string;
  region: string | null;
  city: string | null;
  stars: number | null;
  rating: number | null;
  image_url: string | null;
  providers: string[];
  airports: string[];
  nights: number[];
  meals: string[];
  available: number;
  unavailable: number;
  min_pp: number | null;
  median_pp: number | null;
  watched: boolean;
  blacklisted: boolean;
  back_in_stock: number;
}

export interface HotelResponse {
  hotel: HotelSummary;
  offers: OfferResponse[];
  /** lista wariantów ucięta do 600 (podsumowanie i kalendarz liczą wszystko) */
  offers_truncated?: boolean;
  calendar: CalendarCell[];
  back_ids: string[];
}

export interface WatchedHotelStatus {
  name: string;
  country: string;
  added_at: string;
  target_pp: number | null;
  available: number;
  cheapest: OfferResponse | null;
  below_target: boolean;
  back_in_stock: boolean;
  back_at: string | null;
  sold_out: boolean;
}

export interface ForMeResponse {
  preferences: UserPreferences;
  offers: { offer: OfferResponse; reasons: string[] }[];
  matching_total: number;
}

/** Wynik silnika okazji zapisany przy ofercie (backend app/deals/engine.py). */
export interface DealDetails {
  score?: number | null;
  label?: string;
  confidence?: string;
  discount_pct?: number | null;
  market_ppn?: number | null;
  comparables?: number;
  market_scope?: string | null;
  reasons?: string[];
}

export interface OfferDetailResponse extends OfferResponse {
  first_seen_at: string;
  last_seen_at: string;
  price_history: PriceHistoryResponse[];
  price_change_pct: number | null;
  days_available: number;
}

export interface OffersListResponse {
  offers: OfferResponse[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface FilterOptionsResponse {
  countries: string[];
  regions: string[];
  country_regions?: Record<string, string[]>;
  departure_cities: string[];
  /** lotnisko -> pisownie biur, które obejmuje */
  departure_airports?: Record<string, string[]>;
  /** liczba dostępnych ofert w kraju */
  country_counts?: Record<string, number>;
  providers: string[];
  meal_types: string[];
  transport_types: string[];
}

export interface TravelProfile {
  id: string;
  name: string;
  countries: string[] | null;
  regions: string[] | null;
  departure_cities: string[] | null;
  date_from: string | null;
  date_to: string | null;
  duration_min: number | null;
  duration_max: number | null;
  budget_min: string | null;
  budget_max: string | null;
  adults: number | null;
  children: number | null;
  hotel_stars_min: number | null;
  hotel_rating_min?: number | null;
  min_value_pct?: number | null;
  meal_types: string[] | null;
  providers: string[] | null;
  transport_types?: string[] | null;
  notification_policy?: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface TravelProfileCreate {
  name: string;
  countries?: string[];
  regions?: string[];
  departure_cities?: string[];
  date_from?: string;
  date_to?: string;
  duration_min?: number;
  duration_max?: number;
  budget_min?: number;
  budget_max?: number;
  adults?: number;
  children?: number;
  hotel_stars_min?: number;
  hotel_rating_min?: number;
  min_value_pct?: number;
  meal_types?: string[];
  providers?: string[];
  transport_types?: string[];
  notification_policy?: string;
}

export interface TravelProfileUpdate {
  name?: string;
  countries?: string[];
  regions?: string[];
  departure_cities?: string[];
  date_from?: string;
  date_to?: string;
  duration_min?: number;
  duration_max?: number;
  budget_min?: number;
  budget_max?: number;
  adults?: number;
  children?: number;
  hotel_stars_min?: number;
  hotel_rating_min?: number;
  min_value_pct?: number | null;
  meal_types?: string[];
  providers?: string[];
  transport_types?: string[];
  notification_policy?: string;
  is_active?: boolean;
}

export interface AlertEvent {
  id: string;
  offer_id: string;
  profile_id: string | null;
  alert_type: 'new_match' | 'price_drop' | 'lowest_price' | 'high_score' | 'reappeared' | string;
  message: string;
  metadata_json: Record<string, unknown> | null;
  is_read: boolean;
  triggered_at: string;
}

export interface AlertsListResponse {
  alerts: AlertEvent[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
}

export interface OfferQueryParams {
  page?: number;
  page_size?: number;
  country?: string | string[];
  region?: string | string[];
  provider?: string | string[];
  departure_city?: string | string[];
  meal_type?: string | string[];
  transport_type?: string;
  hotel_stars?: number | number[];
  hotel_stars_min?: number;
  hotel_rating_min?: number;
  deal_score_min?: number;
  /** min. % taniej niż zwykle */
  value_min?: number;
  /** tylko ceny sprawdzone w ciągu N godzin */
  fresh_hours?: number;
  price_min?: number;
  price_max?: number;
  date_from?: string;
  date_to?: string;
  duration_min?: number;
  duration_max?: number;
  adults?: number;
  children?: number;
  search?: string;
  available_only?: boolean;
  /** budżet na cały wyjazd */
  price_total_max?: number;
  /** plaża najwyżej N m od hotelu (OpenStreetMap; bez pomiaru liczy się "przy plaży" od biura) */
  beach_max_m?: number;
  /** dojazd z lotniska najwyżej N min */
  transfer_max_min?: number;
  /** udogodnienia hotelu, wszystkie wymagane */
  hotel_tag?: string[];
  sort_by?: string;
  sort_order?: 'asc' | 'desc';
}

// --- OFFER ANALYZER SCHEMAS ---

export interface TargetOfferSummary {
  external_id: string;
  provider: string;
  title: string;
  country: string;
  region?: string | null;
  city?: string | null;
  hotel_name: string;
  hotel_stars?: number | null;
  hotel_rating?: number | null;
  departure_date: string;
  return_date: string;
  duration_nights: number;
  departure_city: string;
  adults: number;
  children: number;
  meal_type: string;
  transport_type: string;
  price_total: number;
  price_per_person: number;
  currency: string;
  offer_url?: string | null;
  image_url?: string | null;
}

export interface SimilarOfferItem {
  id?: string | null;
  external_id: string;
  provider: string;
  title: string;
  hotel_name: string;
  country: string;
  region?: string | null;
  hotel_stars?: number | null;
  departure_date: string;
  duration_nights: number;
  meal_type: string;
  departure_city: string;
  price_per_person: number;
  similarity_score: number;
  explanations: string[];
  offer_url?: string | null;
  transport_type?: string;
}

export interface SimilarityAnalysis {
  candidates_count: number;
  top_matches: SimilarOfferItem[];
}

export interface PriceAnalysis {
  min_price: number;
  max_price: number;
  mean_price: number;
  median_price: number;
  std_dev: number;
  percentile_25: number;
  percentile_75: number;
  target_price: number;
  price_per_day: number;
  price_per_person_per_day: number;
  price_diff_amount: number;
  price_diff_pct: number;
  position_summary: string;
}

export interface MarketPosition {
  cheaper_than_pct: number;
  more_expensive_than_pct: number;
  price_percentile: number;
  rank_position: number;
  total_candidates: number;
  rank_summary: string;
}

export interface PriceEfficiency {
  daily_rate: number;
  person_daily_rate: number;
  market_avg_person_daily_rate: number;
  efficiency_score: number;
  summary: string;
}

export interface OfferQuality {
  quality_score: number;
  completeness_pct: number;
  highlights: string[];
}

export interface ConfidenceScore {
  score: number;
  level: string;
  data_points_count: number;
  has_price_history: boolean;
  completeness_pct: number;
  explanations: string[];
}

export interface DealScoreComponentSchema {
  name: string;
  score: number;
  weight: number;
  weighted_score: number;
  impact?: number;
  explanation?: string | null;
}

export interface DealScoreBreakdown {
  total_score: number;
  raw_score: number;
  summary: string;
  value_score?: number;
  confidence?: ConfidenceScore;
  components: DealScoreComponentSchema[];
  explanations?: string[];
}

export interface Recommendation {
  verdict_badge: string;
  verdict_color: string;
  title: string;
  takeaways: string[];
}

export interface HistogramBin {
  bin_label: string;
  bin_min: number;
  bin_max: number;
  count: number;
  is_target_bin: boolean;
}

export interface BoxPlotData {
  min_val: number;
  q1: number;
  median: number;
  q3: number;
  max_val: number;
  target_val: number;
}

export interface VisualizationData {
  histogram_bins: HistogramBin[];
  box_plot: BoxPlotData;
  deal_score_breakdown: DealScoreComponentSchema[];
}

export interface OfferAnalysisReport {
  analysis_id: string;
  target_type: string;
  started_at: string;
  finished_at?: string | null;
  duration_ms?: number | null;
  framework_version: string;
  cache_used: boolean;
  target_offer: TargetOfferSummary;
  similarity: SimilarityAnalysis;
  statistics: PriceAnalysis;
  market_position: MarketPosition;
  price_efficiency: PriceEfficiency;
  offer_quality: OfferQuality;
  deal_score: DealScoreBreakdown;
  recommendation: Recommendation;
  charts: VisualizationData;
}

// --- RESEARCH WORKSPACE SCHEMAS ---

export interface SessionResponse {
  id: string;
  name: string;
  description?: string | null;
  is_active: boolean;
  created_at: string;
  updated_at: string;
  collections_count: number;
  items_count: number;
}

export interface DuplicateCheckResponse {
  is_duplicate: boolean;
  existing_item_id?: string | null;
  existing_session_id?: string | null;
  existing_session_name?: string | null;
  is_in_current_session: boolean;
}

export interface ChangeDelta {
  metric: string;
  old_value: unknown;
  new_value: unknown;
  diff_text: string;
  is_positive?: boolean | null;
}

export interface ChangeDetectionReport {
  item_id: string;
  previous_analysis_id?: string | null;
  latest_analysis_id: string;
  compared_at: string;
  deltas: ChangeDelta[];
  summary: string;
}

export interface WorkspaceItemResponse {
  id: string;
  session_id: string;
  collection_id?: string | null;
  offer_url: string;
  offer_id?: string | null;
  is_pinned: boolean;
  tags: string[];
  notes: string[];
  latest_report?: OfferAnalysisReport | null;
  history_count: number;
  change_detection?: ChangeDetectionReport | null;
  created_at: string;
  updated_at: string;
}

export interface ComparisonMatrixRow {
  label: string;
  values: unknown[];
  best_indices: number[];
}

export interface MultiOfferCompareReport {
  item_ids: string[];
  items: WorkspaceItemResponse[];
  matrix: Record<string, ComparisonMatrixRow>;
  best_overall_index: number;
  best_value_index: number;
  cheapest_index: number;
  highest_standard_index: number;
  upgrade_recommendation: string;
}

// --- SEASONAL ANALYTICS V2 SCHEMAS ---

export interface SeasonalQueryParams {
  country?: string | string[];
  region?: string | string[];
  departure_month?: number | number[];
  travel_length?: number | string;
  duration_min?: number;
  duration_max?: number;
  transport_type?: string | string[];
  meal_type?: string | string[];
  hotel_stars?: number | number[];
  hotel_stars_min?: number;
  hotel_rating_min?: number;
  provider?: string | string[];
  departure_city?: string | string[];
  adults?: number;
  children?: number;
  price_min?: number;
  price_max?: number;
  deal_score_min?: number;
  value_score_min?: number;
  is_last_minute?: boolean;
  is_first_minute?: boolean;
}

export interface SeasonalExecutiveSummary {
  cheapest_month?: {
    month: number;
    name: string;
    season: string;
    avg_price: number;
    min_price: number;
  } | null;
  most_expensive_month?: {
    month: number;
    name: string;
    season: string;
    avg_price: number;
  } | null;
  potential_savings?: {
    amount: number;
    percentage: number;
  } | null;
  best_value_month?: {
    month: number;
    name: string;
    value_score: number;
    avg_price: number;
  } | null;
  biggest_price_drop?: {
    description: string;
    drop_amount: number;
    drop_pct: number;
  } | null;
}

export interface MonthlyHeatmapItem {
  month: number;
  month_name: string;
  season: string;
  avg_price: number;
  median_price: number;
  min_price: number;
  max_price: number;
  p10: number;
  p25: number;
  p75: number;
  p90: number;
  offer_count: number;
  avg_deal_score: number;
  avg_value_score: number;
  price_level: 'low' | 'medium' | 'high';
}

export interface PriceTrendPoint {
  period: string;
  month: number;
  month_name: string;
  avg: number;
  median: number;
  min: number;
  max: number;
  p10: number;
  p25: number;
  p75: number;
  p90: number;
  count: number;
}

export interface DistributionBucket {
  range_min: number;
  range_max: number;
  label: string;
  count: number;
}

export interface BoxPlotData {
  min: number;
  p25: number;
  median: number;
  p75: number;
  max: number;
  mean: number;
}

export interface PriceDistribution {
  buckets: DistributionBucket[];
  box_plot: BoxPlotData;
  market_median: number;
  best_deals_threshold: number;
}

export interface SeasonalityScore {
  score: number;
  level: string;
  description: string;
}

export interface LeadTimeBreakdown {
  window: string;
  avg_price: number;
  count: number;
}

export interface BestTimeToBuy {
  recommendation: 'BUY_NOW' | 'WAIT' | 'TOO_EARLY' | 'TOO_LATE';
  title: string;
  explanation: string;
  estimated_savings_pct: number;
  lead_time_breakdown: LeadTimeBreakdown[];
}

export interface RegionalStat {
  country: string;
  region: string | null;
  avg_price: number;
  median_price: number;
  cheapest_month_name: string;
  most_expensive_month_name: string;
  seasonality_score: number;
  avg_deal_score: number;
  avg_value_score: number;
  offer_count: number;
}

export interface ProviderStat {
  provider: string;
  avg_price: number;
  median_price: number;
  avg_deal_score: number;
  avg_value_score: number;
  cheapest_month_name: string;
  offer_count: number;
}

export interface MonthlyTransportItem {
  month: number;
  month_name: string;
  flight_avg: number;
  self_avg: number;
}

export interface TransportAnalysis {
  flight_avg_price: number | null;
  self_transport_avg_price: number | null;
  flight_premium: number | null;
  transport_split: Record<string, number>;
  monthly_comparison: MonthlyTransportItem[];
}

export interface PriceForecast {
  next_month_name: string;
  expected_price: number;
  confidence_pct: number;
  trend_direction: '↓↓' | '↓' | '→' | '↑' | '↑↑';
  summary: string;
}

export interface EmptyStateDiagnostics {
  has_data: boolean;
  reason?: string | null;
  conflicting_filters: string[];
  suggested_countries: string[];
}

export interface SeasonalAnalyticsResponse {
  total_offers_analyzed: number;
  active_filters: Record<string, unknown>;
  executive_summary: SeasonalExecutiveSummary;
  monthly_heatmap: MonthlyHeatmapItem[];
  price_trends: PriceTrendPoint[];
  price_distribution: PriceDistribution;
  seasonality_score: SeasonalityScore;
  best_time_to_buy: BestTimeToBuy;
  regional_comparison: RegionalStat[];
  provider_comparison: ProviderStat[];
  transport_analysis: TransportAnalysis;
  price_forecast: PriceForecast;
  smart_insights: string[];
  diagnostics: EmptyStateDiagnostics;
}


// --- Okazje, pogoda, koszt wyjazdu, opinie, porównanie, ustawienia ---

export interface DealDetailResponse {
  offer_id: string;
  score: number | null;
  label: string;
  confidence: string;
  discount_pct: number | null;
  market_ppn: number | null;
  offer_ppn: number;
  comparables: number;
  market_scope: string | null;
  history: Record<string, unknown>;
  reasons: string[];
  valid_for_alerts: boolean;
  validation_problems: string[];
}

export interface DealOffer {
  offer: OfferResponse;
  reasons: string[];
}

export interface WatchlistItem {
  offer: OfferResponse;
  watched_price_per_person: string | null;
  price_change_pct: number | null;
  watched_since: string;
}

export interface WeatherResponse {
  available: boolean;
  reason?: string;
  partial?: boolean;
  source?: 'forecast' | 'climate' | 'mixed';
  air_temp_max?: number | null;
  air_temp_min?: number | null;
  sea_temp?: number | null;
  sunshine_hours?: number | null;
  rainy_days?: number | null;
  precipitation_mm?: number | null;
  trip_days?: number;
  summary?: string;
  location?: { label: string; precision: string };
}

export interface TripCostItem {
  key: string;
  label: string;
  amount_pln: number;
  kind: string;
  note: string | null;
}

export interface TripCostResponse {
  currency: string;
  package_price: number;
  extras_total: number;
  total: number;
  total_per_person: number;
  extras_pct: number | null;
  items: TripCostItem[];
  warnings: string[];
}

export interface ReviewSource {
  source: string;
  label: string;
  rating: number;
  review_count: number | null;
  positive_pct: number | null;
  categories: Record<string, { label: string; score: number }>;
}

export interface ReviewsResponse {
  has_data: boolean;
  rating: number | null;
  review_count: number | null;
  sources: ReviewSource[];
  pros: string[];
  cons: string[];
  note: string | null;
}

export interface BestTimeResponse {
  country: string;
  offers_considered: number;
  offers_with_history: number;
  lead_days: number | null;
  curve: { bucket: string; days_to: number; relative_price_pct: number | null }[];
  recommendation: {
    verdict: 'insufficient_data' | 'info' | 'buy_now' | 'wait' | 'stable' | string;
    message: string;
    cheapest_bucket?: string;
    current_bucket?: string;
  };
}

export interface CompareEntry {
  offer: OfferResponse;
  trip_cost: TripCostResponse;
  weather: WeatherResponse;
  reviews: ReviewsResponse;
  real_cost_per_person_per_night: number;
}

export interface CompareResponse {
  offers: CompareEntry[];
  best: Record<string, string | null>;
  missing_ids: string[];
}

export interface ImportSettings {
  countries: string[];
  departure_cities: string[];
  interval_minutes: number;
  include_profile_countries: boolean;
  paused: boolean;
}

export interface ImportOptions {
  countries: string[];
  departure_cities: string[];
  env_defaults: { countries: string[]; departure_cities: string[]; interval_minutes: number };
}

export interface AlertSettings {
  watch_min_drop_pct: number;
  watch_min_drop_pln: number;
  search_min_drop_pct: number;
  search_min_drop_pln: number;
  max_per_search: number;
  good_deal_score: number;
  great_deal_score: number;
  price_error_alerts: boolean;
  price_error_min_discount_pct: number;
  price_error_my_airports_only: boolean;
}

export interface RetentionRun {
  dry_run: boolean;
  started_at: string;
  finished_at: string | null;
  counts: Record<string, number>;
  total: number;
  vacuumed: string[];
  error: string | null;
}

export interface StorageReport {
  database_bytes: number;
  tables: { name: string; bytes: number; approx_rows: number }[];
  offers_by_status: Record<string, number>;
  legacy_offers: number;
  price_history_rows: number;
  archive_rows: number;
  archived_offers: number;
  last_run: RetentionRun | null;
  policy: Record<string, number | boolean>;
}

export interface SettingsStatus {
  offers_total: number;
  offers_available: number;
  offers_scored: number;
  last_seen_at: string | null;
  providers: { provider: string; offers: number; last_seen_at: string | null }[];
  countries: { country: string; offers: number }[];
  scheduler: { enabled: boolean; running: boolean; import_running: boolean; next_runs: Record<string, string | null> };
  telegram_configured: boolean;
  auth_disabled: boolean;
}

export interface AirportCost {
  transport_round_trip_pln: number;
  parking_per_day_pln: number;
}

export interface TripCostSettings {
  airports: Record<string, AirportCost>;
  default_airport: AirportCost | null;
  checked_bag_per_person_pln: number;
  tips_per_person_per_day_pln: Record<string, number>;
  default_tips_per_person_per_day_pln: number;
  extra_per_person_pln: number;
  include_visa: boolean;
  include_local_taxes: boolean;
  eur_pln_fallback: number;
  usd_pln_fallback: number;
}

/** Profil wyszukiwania: dla kogo szukamy (własny skład, lotniska, budżet, czarna lista, alerty). */
export interface SearchProfileInfo {
  id: string;
  name: string;
  emoji: string | null;
  telegram_chat_id: string | null;
  is_main: boolean;
  is_current: boolean;
  party_label: string;
  family_pricing: boolean;
  home_airports: string[];
  saved_searches: number;
}

export interface SearchProfilesResponse {
  current: string;
  profiles: SearchProfileInfo[];
}
