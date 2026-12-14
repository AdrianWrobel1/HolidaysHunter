// „Odkrywaj”: karty ofert do przesuwania; aplikacja uczy się gustu i woli prawdziwe okazje.

import type { OfferResponse } from '@/types/api';

export type SwipeDecision = 'nope' | 'like' | 'love';

export interface DiscoverCard {
  offer: OfferResponse;
  match: number;
  explore: boolean;
  why: string[];
}

export interface DiscoverQueue {
  cards: DiscoverCard[];
  swipes: number;
  likes: number;
  learning_pct: number;
  mode: 'surprise' | 'mine';
  filters: string[];
  pool: number;
}

export interface LikedItem {
  swipe_id: string;
  decision: SwipeDecision;
  swiped_at: string;
  offer: OfferResponse | null;
  hotel_name: string;
  country: string;
  price_pp_then: number | null;
}

export interface TasteValue {
  value: string;
  label: string;
  likes: number;
  nopes: number;
  weight: number;
}

export interface Taste {
  swipes: number;
  likes: number;
  loves: number;
  learning_pct: number;
  dimensions: { dimension: string; title: string; liked: TasteValue[]; disliked: TasteValue[] }[];
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`/api/discover${path}`, {
    credentials: 'same-origin',
    cache: 'no-store',
    ...init,
    headers: init?.body ? { 'Content-Type': 'application/json' } : undefined,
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

export const fetchQueue = (mode: 'surprise' | 'mine', exclude: string[] = [], limit = 12) => {
  const p = new URLSearchParams({ mode, limit: String(limit) });
  if (exclude.length) p.set('exclude', exclude.slice(-60).join(','));
  return req<DiscoverQueue>(`/queue?${p}`);
};
export const sendSwipe = (offerId: string, decision: SwipeDecision) =>
  req<{ id: string; watched: boolean; swipes: number; learning_pct: number }>('/swipe', {
    method: 'POST',
    body: JSON.stringify({ offer_id: offerId, decision }),
  });
export const undoSwipe = () => req<{ decision: SwipeDecision; offer: OfferResponse | null }>('/undo', { method: 'POST' });
export const fetchLiked = () => req<LikedItem[]>('/liked');
export const unlike = (swipeId: string) => req<void>(`/liked/${swipeId}`, { method: 'DELETE' });
export const fetchTaste = () => req<Taste>('/taste');
export const resetTaste = () => req<void>('/taste', { method: 'DELETE' });
