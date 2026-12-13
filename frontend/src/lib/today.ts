// Ekran „Dziś”: co się zmieniło od ostatniej wizyty.

import type { OfferResponse } from '@/types/api';
import type { TripChecklist } from './trips';

export interface WatchedDrop {
  offer: OfferResponse;
  before_pp: number;
  now_pp: number;
  drop_pp: number;
  drop_pct: number;
}

export interface PriceErrorSignal {
  level: 'error' | 'ultra';
  label: string;
  discount_pct: number;
  market_pp: number;
  saving_pp: number;
  comparables: number;
  modified_z: number | null;
  where: string;
}

export interface TodayAlert {
  id: string;
  alert_type: string;
  message: string;
  triggered_at: string;
  is_read: boolean;
  previous_price: string | null;
  current_price: string | null;
  offer: OfferResponse | null;
}

export interface TodayResponse {
  since: string;
  now: string;
  last_import_at: string | null;
  counts: { watched_drops: number; watched_gone: number; new_for_you: number; price_errors: number; alerts: number };
  watched_drops: WatchedDrop[];
  watched_gone: { offer: OfferResponse; since: string }[];
  price_errors: { offer: OfferResponse; signal: PriceErrorSignal }[];
  new_for_you: { offer: OfferResponse; reasons: string[] }[];
  alerts: TodayAlert[];
  trips: Omit<TripChecklist, 'items'>[];
}

export async function fetchToday(markSeen = true): Promise<TodayResponse> {
  const res = await fetch(`/api/today?mark_seen=${markSeen}`, { credentials: 'same-origin', cache: 'no-store' });
  if (res.status === 401 && typeof window !== 'undefined') {
    window.location.href = `/login?next=${encodeURIComponent('/dzis')}`;
  }
  if (!res.ok) throw new Error(`Błąd ${res.status}`);
  return res.json();
}
