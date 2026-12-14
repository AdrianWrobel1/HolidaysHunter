'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import {
  addToBlacklist,
  fetchBackInStock,
  fetchBlacklist,
  fetchWatchedHotels,
  saveBlacklist,
  unwatchHotel,
  watchHotel,
} from '@/lib/api';
import type { Blacklist, FlightPrefs, OfferResponse, OfferWarning, WeatherPrefs, WeatherResponse } from '@/types/api';

/* ---------------- hotel ---------------- */

export const hotelHref = (o: { hotel_name: string; country: string }) =>
  `/hotel?${new URLSearchParams({ nazwa: o.hotel_name, kraj: o.country }).toString()}`;

/* ---------------- pogoda pod Ciebie ---------------- */

export interface WeatherFit {
  /** 0–100: jak bardzo ta pogoda pasuje do Twoich preferencji */
  score: number;
  label: string;
  tone: 'good' | 'ok' | 'bad';
  reasons: string[];
}

const HEAT_PENALTY = { low: 15, medium: 10, high: 6 } as const;
const COLD_PENALTY = 8;
const SEA_PENALTY = 8;
const fmt = (n: number) => n.toLocaleString('pl-PL', { maximumFractionDigits: 1 });

/**
 * Ocena pogody wg Twoich preferencji, nie „im cieplej, tym lepiej”.
 * Temperatura w Twoim przedziale = 100; każdy stopień ponad górną granicę kosztuje
 * tym więcej, im gorzej znosisz upał; zimniej niż chcesz i zimne morze też odejmują.
 */
export function weatherFit(w: Pick<WeatherResponse, 'available' | 'air_temp_max' | 'sea_temp' | 'rainy_days' | 'trip_days'> | null | undefined, prefs: WeatherPrefs): WeatherFit | null {
  if (!w?.available || w.air_temp_max === null || w.air_temp_max === undefined) return null;
  let score = 100;
  const reasons: string[] = [];
  const air = w.air_temp_max;
  if (air > prefs.air_max) {
    const d = air - prefs.air_max;
    score -= d * HEAT_PENALTY[prefs.heat_tolerance];
    reasons.push(`za gorąco o ${fmt(d)}°C (${fmt(air)}°C)`);
  } else if (air < prefs.air_min) {
    const d = prefs.air_min - air;
    score -= d * COLD_PENALTY;
    reasons.push(`za chłodno o ${fmt(d)}°C (${fmt(air)}°C)`);
  } else {
    reasons.push(`${fmt(air)}°C, tak jak lubisz`);
  }
  if (prefs.sea_min !== null && w.sea_temp !== null && w.sea_temp !== undefined) {
    if (w.sea_temp < prefs.sea_min) {
      score -= (prefs.sea_min - w.sea_temp) * SEA_PENALTY;
      reasons.push(`morze ${fmt(w.sea_temp)}°C (chcesz min. ${fmt(prefs.sea_min)}°C)`);
    } else {
      reasons.push(`morze ${fmt(w.sea_temp)}°C`);
    }
  }
  if (prefs.rain_matters && w.rainy_days && w.trip_days) {
    const share = w.rainy_days / w.trip_days;
    if (share > 0.25) {
      score -= Math.round((share - 0.25) * 60);
      reasons.push(`deszcz w ${fmt(w.rainy_days)} z ${w.trip_days} dni`);
    }
  }
  score = Math.max(0, Math.min(100, Math.round(score)));
  const [label, tone]: [string, WeatherFit['tone']] =
    score >= 85 ? ['Pogoda idealna dla Ciebie', 'good'] : score >= 60 ? ['Pogoda dobra dla Ciebie', 'ok'] : score >= 35 ? ['Pogoda tak sobie', 'ok'] : ['Pogoda nie dla Ciebie', 'bad'];
  return { score, label, tone, reasons };
}

/* ---------------- godziny lotów i realny czas wypoczynku ---------------- */

const toMin = (hhmm: string | null | undefined): number | null => {
  if (!hhmm || !/^\d{1,2}:\d{2}$/.test(hhmm)) return null;
  const [h, m] = hhmm.split(':').map(Number);
  return h * 60 + m;
};
const isNight = (m: number) => m >= 22 * 60 || m < 6 * 60;

/** Ostrzeżenia o godzinach lotów wg Twojego profilu (nocne loty liczy już serwer). */
export function flightTimeWarnings(offer: Pick<OfferResponse, 'outbound_time' | 'return_time'>, f: FlightPrefs): OfferWarning[] {
  const out: OfferWarning[] = [];
  const o = toMin(offer.outbound_time);
  const r = toMin(offer.return_time);
  const late = toMin(f.latest_good_outbound);
  const early = toMin(f.earliest_good_return);
  if (o !== null && late !== null && o > late && !isNight(o)) out.push({ code: 'late_outbound', label: `Późny wylot (${offer.outbound_time}): pierwszy dzień w podróży` });
  if (r !== null && early !== null && r < early && !isNight(r)) out.push({ code: 'early_return', label: `Wczesny powrót (${offer.return_time}): ostatni dzień stracony` });
  return out;
}

/** Orientacyjny czas lotu w jedną stronę z Polski (godz.). */
const FLIGHT_HOURS: Record<string, number> = {
  Bułgaria: 2, Chorwacja: 1.8, Czarnogóra: 2, Albania: 2.2, Grecja: 2.5, Włochy: 2.2, Malta: 2.8, Turcja: 3, Cypr: 3.5,
  Tunezja: 3, Hiszpania: 3.8, Portugalia: 4, Egipt: 4, Maroko: 4.5, 'Wyspy Kanaryjskie': 5.5, Madera: 5.2, Jordania: 4,
  'Zjednoczone Emiraty Arabskie': 6, Oman: 6.5, Zanzibar: 9, Kenia: 9, Tajlandia: 11, Dominikana: 11, Meksyk: 12, 'Sri Lanka': 10,
};

export interface RestTime {
  /** godziny od zameldowania (przyjazdu do hotelu) do wyjazdu z hotelu */
  hours: number;
  /** pełne doby wypoczynku */
  days: number;
  /** ile godzin „nominalnie” (noce × 24) */
  nominalHours: number;
  /** zł za godzinę wypoczynku na osobę */
  costPerHour: number;
  arriveHotel: string;
  leaveHotel: string;
  flightHours: number;
  /** godziny lotów nieznane: przyjęto południe */
  estimated: boolean;
  lost: string[];
}

const hhmm = (m: number) => {
  const mm = ((Math.round(m) % 1440) + 1440) % 1440;
  return `${String(Math.floor(mm / 60)).padStart(2, '0')}:${String(mm % 60).padStart(2, '0')}`;
};

/**
 * Ile naprawdę odpoczywasz: od dotarcia do hotelu (wylot + lot + ~1 h na lotnisku + transfer)
 * do wyjazdu z hotelu (powrót − 2 h na lotnisku − transfer). Bez stref czasowych: to szacunek.
 */
export function restTime(
  offer: Pick<OfferResponse, 'departure_date' | 'return_date' | 'outbound_time' | 'return_time' | 'duration_nights' | 'price_per_person' | 'country'>,
  f: FlightPrefs,
): RestTime {
  const flightHours = FLIGHT_HOURS[offer.country] ?? 3.5;
  const out = toMin(offer.outbound_time);
  const back = toMin(offer.return_time);
  const estimated = out === null || back === null;
  const arrive = (out ?? 12 * 60) + (flightHours + 1 + f.transfer_hours) * 60;
  const leave = (back ?? 12 * 60) - (2 + f.transfer_hours) * 60;
  const days = Math.round((new Date(offer.return_date).getTime() - new Date(offer.departure_date).getTime()) / 86_400_000);
  const hours = Math.max(0, (days * 1440 + leave - arrive) / 60);
  const lost: string[] = [];
  // bez prawdziwych godzin lotów nie straszymy "straconym dniem"
  if (!estimated && arrive >= 18 * 60) lost.push(`Do hotelu dotrzesz ok. ${hhmm(arrive)}${arrive >= 1440 ? ' następnego dnia' : ''}: pierwszy dzień w podróży.`);
  if (!estimated && leave <= 10 * 60) lost.push(`Z hotelu wyjeżdżasz ok. ${leave < 0 ? hhmm(leave) + ' (dzień wcześniej w nocy)' : hhmm(leave)}: ostatni dzień stracony.`);
  return {
    hours: Math.round(hours),
    days: Math.round((hours / 24) * 10) / 10,
    nominalHours: offer.duration_nights * 24,
    costPerHour: hours > 0 ? Number(offer.price_per_person) / hours : 0,
    arriveHotel: hhmm(arrive),
    leaveHotel: hhmm(leave),
    flightHours,
    estimated,
    lost,
  };
}

/* ---------------- czarna lista, „wróciła”, obserwowane hotele ---------------- */

export const EMPTY_BLACKLIST: Blacklist = { countries: [], regions: [], hotels: [], providers: [], offer_ids: [] };

export function useBlacklist() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['blacklist'], queryFn: fetchBlacklist, staleTime: 5 * 60_000 });
  const refresh = (saved: Blacklist) => {
    qc.setQueryData(['blacklist'], saved);
    // wszystko, co pokazuje oferty, liczy się od nowa
    for (const key of ['offers', 'deals-for-me', 'calendar', 'hotel', 'deals-top', 'deals-last', 'same-hotel', 'similar', 'hotel-ranking', 'hotel-score']) qc.invalidateQueries({ queryKey: [key] });
  };
  const save = useMutation({ mutationFn: saveBlacklist, onSuccess: refresh });
  const add = useMutation({
    mutationFn: (a: { kind: 'country' | 'region' | 'hotel' | 'provider' | 'offer'; value: string; country?: string }) => addToBlacklist(a.kind, a.value, a.country),
    onSuccess: refresh,
  });
  return { blacklist: q.data ?? EMPTY_BLACKLIST, loaded: q.isSuccess, save, add };
}

/** id oferty -> kiedy znów można ją kupić (ostatnie 14 dni). */
export function useBackInStock() {
  const q = useQuery({ queryKey: ['offers-back'], queryFn: fetchBackInStock, staleTime: 10 * 60_000, retry: 0 });
  return q.data ?? {};
}

export function useWatchedHotels() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['watched-hotels'], queryFn: fetchWatchedHotels });
  const done = () => {
    qc.invalidateQueries({ queryKey: ['watched-hotels'] });
    qc.invalidateQueries({ queryKey: ['hotel'] });
  };
  const watch = useMutation({ mutationFn: (h: { name: string; country: string; target_pp?: number | null }) => watchHotel(h.name, h.country, h.target_pp), onSuccess: done });
  const unwatch = useMutation({ mutationFn: (h: { name: string; country: string }) => unwatchHotel(h.name, h.country), onSuccess: done });
  return { hotels: q.data ?? [], query: q, watch, unwatch };
}
