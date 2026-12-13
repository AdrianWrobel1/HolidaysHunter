'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useEffect, useState } from 'react';

import { fetchPreferences, savePreferences } from '@/lib/api';
import { flightTimeWarnings } from '@/lib/personal';
import type { FlightPrefs, OfferResponse, OfferWarning, UserPreferences } from '@/types/api';

/** Ustawienia, gdy kreator jeszcze nie był uruchomiony (takie same jak na serwerze). */
export const DEFAULT_USER_PREFERENCES: UserPreferences = {
  onboarded: false,
  home_airports: [],
  budget_pp_max: null,
  date_from: null,
  date_to: null,
  nights_min: null,
  nights_max: null,
  adults: 2,
  children: 0,
  countries: [],
  meals: [],
  stars_min: null,
  min_value_pct: 15,
  max_price_age_hours: 6,
  display_name: null,
  child_ages: [],
  child_birth_dates: [],
  family_pricing: true,
  budget_total_max: null,
  airports_strict: false,
  weather: { air_min: 24, air_max: 30, sea_min: 22, heat_tolerance: 'medium', rain_matters: true },
  flights: { latest_good_outbound: '14:00', earliest_good_return: '10:00', avoid_night_flights: false, transfer_hours: 1.5 },
  tutorial_done: false,
  vacation: {
    leave_days: 5,
    voivodeship: null,
    workdays: [0, 1, 2, 3, 4],
    extra_days_off: [],
    holidays_off: true,
    school_only: false,
    buffer_after_return: false,
    work_end: null,
  },
};

/** Odpowiedzi z kreatora (serwer). Wspólne dla wszystkich kart, pobierane raz. */
export function useUserPreferences() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['preferences'], queryFn: fetchPreferences, staleTime: 5 * 60_000 });
  const save = useMutation({
    mutationFn: savePreferences,
    onSuccess: (saved) => {
      qc.setQueryData(['preferences'], saved);
      qc.invalidateQueries({ queryKey: ['deals-for-me'] });
    },
  });
  // starszy serwer może nie znać nowych pól: uzupełnij domyślnymi
  const prefs = q.data ? { ...DEFAULT_USER_PREFERENCES, ...q.data } : DEFAULT_USER_PREFERENCES;
  return { prefs, loaded: q.isSuccess, isError: q.isError, save };
}

/** Bieżący czas odświeżany co minutę (do "Sprawdzone 4 min temu"). */
export function useNow(intervalMs = 60_000): number {
  const [now, setNow] = useState(() => Date.now());
  useEffect(() => {
    const t = setInterval(() => setNow(Date.now()), intervalMs);
    return () => clearInterval(t);
  }, [intervalMs]);
  return now;
}

export interface PriceAge {
  minutes: number;
  label: string;
  /** Cena starsza niż próg: blokujemy ją jak stary kurs. */
  stale: boolean;
}

export function priceAge(lastSeen: string | null | undefined, maxAgeHours: number, now = Date.now()): PriceAge | null {
  if (!lastSeen) return null;
  const minutes = Math.max(0, Math.round((now - new Date(lastSeen).getTime()) / 60_000));
  let ago: string;
  if (minutes < 1) ago = 'przed chwilą';
  else if (minutes < 60) ago = `${minutes} min temu`;
  else if (minutes < 24 * 60) ago = `${Math.round(minutes / 60)} godz. temu`;
  else {
    const d = Math.round(minutes / (24 * 60));
    ago = d === 1 ? 'wczoraj' : `${d} dni temu`;
  }
  return { minutes, label: `Sprawdzone ${ago}`, stale: minutes > maxAgeHours * 60 };
}

/** Ostrzeżenia z serwera + "inne lotnisko" (zależy od tego, skąd lecisz) + godziny lotów wg profilu. */
export function cardWarnings(offer: OfferResponse, homeAirports: string[], flights?: FlightPrefs): OfferWarning[] {
  const list = [...(offer.warnings ?? [])];
  if (flights) list.push(...flightTimeWarnings(offer, flights));
  const airport = offer.departure_airport || offer.departure_city;
  if (homeAirports.length && airport && !homeAirports.includes(airport)) {
    list.unshift({ code: 'other_airport', label: `Inne lotnisko: ${airport} (lecisz z: ${homeAirports.join(', ')})` });
  }
  return list;
}

const pln = new Intl.NumberFormat('pl-PL', { maximumFractionDigits: 0, useGrouping: 'always' });
export const formatZl = (n: number) => `${pln.format(Math.round(n))} zł`;

/** Teksty dużej liczby: "−37%" i "680 zł taniej niż zwykle". */
export function valueText(v: NonNullable<OfferResponse['value']>): { big: string; sub: string; tone: 'good' | 'neutral' | 'bad' } {
  const pct = Math.round(v.pct);
  if (pct >= 1) return { big: `−${pct}%`, sub: `${formatZl(v.amount_pp)} taniej niż zwykle`, tone: 'good' };
  if (pct <= -1) return { big: `+${Math.abs(pct)}%`, sub: `${formatZl(Math.abs(v.amount_pp))} drożej niż zwykle`, tone: 'bad' };
  return { big: '±0%', sub: 'cena jak zwykle', tone: 'neutral' };
}
