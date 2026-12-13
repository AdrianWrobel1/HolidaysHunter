import type { TravelProfile, TravelProfileCreate } from '@/types/api';
import { DEFAULT_SORT, summarize, type SearchFilters } from './searchParams';

/** Zapisane wyszukiwanie (profil w backendzie) -> filtry wyszukiwarki. */
export function profileToFilters(p: TravelProfile): SearchFilters {
  return {
    countries: p.countries ?? [],
    regions: p.regions ?? [],
    departureCities: p.departure_cities ?? [],
    meals: p.meal_types ?? [],
    providers: p.providers ?? [],
    dateFrom: p.date_from ?? undefined,
    dateTo: p.date_to ?? undefined,
    nightsMin: p.duration_min ?? undefined,
    nightsMax: p.duration_max ?? undefined,
    starsMin: p.hotel_stars_min ?? undefined,
    priceMin: p.budget_min ? Number(p.budget_min) : undefined,
    priceMax: p.budget_max ? Number(p.budget_max) : undefined,
    adults: p.adults ?? undefined,
    children: p.children ?? undefined,
    // API filtruje po jednym rodzaju transportu; profil z kilkoma zostawiamy bez filtra.
    transport: p.transport_types?.length === 1 ? p.transport_types[0] : undefined,
    ratingMin: p.hotel_rating_min ? Number(p.hotel_rating_min) : undefined,
    valueMin: p.min_value_pct ? Number(p.min_value_pct) : undefined,
    sort: DEFAULT_SORT,
  };
}

/** Filtry wyszukiwarki -> nowy profil. budget_max w backendzie to cena za osobę, tak jak filtr. */
export function filtersToProfile(f: SearchFilters, name?: string): TravelProfileCreate {
  const s = summarize(f);
  return {
    name: name || s.where,
    countries: f.countries.length ? f.countries : undefined,
    regions: f.regions?.length ? f.regions : undefined,
    departure_cities: f.departureCities.length ? f.departureCities : undefined,
    meal_types: f.meals.length ? f.meals : undefined,
    providers: f.providers.length ? f.providers : undefined,
    date_from: f.dateFrom,
    date_to: f.dateTo,
    duration_min: f.nightsMin,
    duration_max: f.nightsMax,
    hotel_stars_min: f.starsMin,
    budget_min: f.priceMin,
    budget_max: f.priceMax,
    adults: f.adults,
    children: f.children,
    transport_types: f.transport ? [f.transport] : undefined,
    hotel_rating_min: f.ratingMin,
    min_value_pct: f.valueMin,
  };
}
