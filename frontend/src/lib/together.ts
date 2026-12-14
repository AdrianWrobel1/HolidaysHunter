// „Wybierzmy razem”: kilka ofert, link dla żony/znajomych, głosy i wspólny faworyt.
// Właściciel używa /api/together (po zalogowaniu), goście /api/public/together/<token>
// (bez logowania; ich klucz głosującego jest w localStorage tej przeglądarki).

import type { OfferResponse } from '@/types/api';

export type VoteValue = 2 | 1 | -1;

export const VOTES: { value: VoteValue; emoji: string; label: string; short: string }[] = [
  { value: -1, emoji: '👎', label: 'Nie', short: 'Nie' },
  { value: 1, emoji: '👍', label: 'Tak', short: 'Tak' },
  { value: 2, emoji: '❤️', label: 'Bardzo chcę', short: 'Bardzo!' },
];
export const voteEmoji = (v: number | null | undefined) => VOTES.find((x) => x.value === v)?.emoji ?? '·';

export interface ItemView {
  hotel_name: string;
  country: string;
  region: string | null;
  city: string | null;
  hotel_stars: number | null;
  hotel_rating: number | null;
  review_count: number | null;
  departure_date: string;
  return_date: string;
  nights: number;
  departure_airport: string;
  outbound_time: string | null;
  return_time: string | null;
  adults: number;
  children: number;
  meal_type: string;
  meal_label: string;
  provider: string;
  price_pp: number;
  price_total: number;
  image_url: string | null;
  offer_url: string | null;
  value_pct: number | null;
  value_amount_pp: number | null;
  available: boolean;
  added_price_pp?: number | null;
  price_change_pp?: number | null;
}

export interface PlanVote {
  voter_id: string;
  name: string;
  is_owner: boolean;
  value: VoteValue;
  label: string;
  comment: string | null;
}

export interface ItemTally {
  rank: number;
  points: number;
  love: number;
  yes: number;
  no: number;
  voted: number;
  missing: string[];
  match: boolean;
  veto: boolean;
}

export interface PlanItem {
  id: string;
  offer_id: string | null;
  note: string | null;
  position: number;
  view: ItemView;
  votes: PlanVote[];
  tally: ItemTally;
}

export interface Favourite {
  state: 'empty' | 'waiting' | 'leading' | 'agreed' | 'split';
  item_id: string | null;
  headline: string;
  detail: string;
}

export interface PlanSummary {
  id: string;
  title: string;
  status: 'open' | 'closed';
  is_open: boolean;
  created_at: string;
  closes_at: string | null;
  items: number;
  voters: number;
  favourite: Favourite;
  offer_ids: string[];
  cover_image: string | null;
}

export interface Plan extends PlanSummary {
  note: string | null;
  owner_name: string;
  token: string;
  share_url: string | null;
  chosen_item_id: string | null;
  plan_items: PlanItem[];
  voter_list: { id: string; name: string; is_owner: boolean; voted: number }[];
  offers: Record<string, OfferResponse>;
}

export interface PublicPlan {
  title: string;
  note: string | null;
  owner_name: string;
  status: string;
  is_open: boolean;
  closes_at: string | null;
  chosen_item_id: string | null;
  items: PlanItem[];
  favourite: Favourite;
  voters: string[];
  me: { voter_id: string; name: string; votes: Record<string, { value: VoteValue; comment: string | null }> } | null;
}

async function req<T>(url: string, init?: RequestInit, opts: { loginRedirect?: boolean } = {}): Promise<T> {
  const res = await fetch(url, {
    credentials: 'same-origin',
    cache: 'no-store',
    ...init,
    headers: { ...(init?.body ? { 'Content-Type': 'application/json' } : {}), ...(init?.headers || {}) },
  });
  if (res.status === 401 && opts.loginRedirect !== false && typeof window !== 'undefined' && window.location.pathname !== '/login') {
    window.location.href = `/login?next=${encodeURIComponent(window.location.pathname + window.location.search)}`;
  }
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    const err = new Error(typeof body.detail === 'string' ? body.detail : `Błąd ${res.status}`) as Error & { status?: number };
    err.status = res.status;
    throw err;
  }
  if (res.status === 204) return undefined as T;
  return res.json();
}

const json = (method: string, body?: unknown): RequestInit => ({ method, body: body === undefined ? undefined : JSON.stringify(body) });

// --- właściciel -------------------------------------------------------------------------------

const B = '/api/together';
export const listPlans = () => req<PlanSummary[]>(B);
export const getPlan = (id: string) => req<Plan>(`${B}/${id}`);
export const createPlan = (body: { title: string; note?: string; owner_name?: string; offer_ids?: string[] }) =>
  req<Plan>(B, json('POST', body));
export const updatePlan = (
  id: string,
  body: Partial<{ title: string; note: string; owner_name: string; status: 'open' | 'closed'; chosen_item_id: string; clear_chosen: boolean }>,
) => req<Plan>(`${B}/${id}`, json('PATCH', body));
export const deletePlan = (id: string) => req<void>(`${B}/${id}`, json('DELETE'));
export const rotateLink = (id: string) => req<Plan>(`${B}/${id}/rotate-link`, json('POST'));
export const addPlanItem = (id: string, offerId: string, note?: string) =>
  req<Plan>(`${B}/${id}/items`, json('POST', { offer_id: offerId, note }));
export const updatePlanItem = (id: string, itemId: string, note: string) =>
  req<Plan>(`${B}/${id}/items/${itemId}`, json('PATCH', { note }));
export const removePlanItem = (id: string, itemId: string) => req<Plan>(`${B}/${id}/items/${itemId}`, json('DELETE'));
export const ownerVote = (id: string, itemId: string, value: VoteValue | null, comment?: string | null) =>
  req<Plan>(`${B}/${id}/votes/${itemId}`, json('PUT', { value, comment }));
export const removeVoter = (id: string, voterId: string) => req<Plan>(`${B}/${id}/voters/${voterId}`, json('DELETE'));

/** Link dla gości: z PUBLIC_APP_URL, a bez niego z adresu tej przeglądarki. */
export function shareLink(plan: Pick<Plan, 'share_url' | 'token'>): { url: string; localOnly: boolean } {
  if (plan.share_url) return { url: plan.share_url, localOnly: false };
  const origin = typeof window !== 'undefined' ? window.location.origin : '';
  const host = typeof window !== 'undefined' ? window.location.hostname : '';
  const localOnly = host === 'localhost' || host === '127.0.0.1' || host.endsWith('.local') || /^192\.168\.|^10\./.test(host);
  return { url: `${origin}/glosuj/${plan.token}`, localOnly };
}

// --- gość -------------------------------------------------------------------------------------

const P = '/api/public/together';
const keyName = (token: string) => `hh-vote-${token}`;

export function voterKey(token: string): string | null {
  try {
    return localStorage.getItem(keyName(token));
  } catch {
    return null;
  }
}

const guestHeaders = (token: string): Record<string, string> => {
  const k = voterKey(token);
  return k ? { 'X-Voter-Key': k } : {};
};

export const getPublicPlan = (token: string) =>
  req<PublicPlan>(`${P}/${encodeURIComponent(token)}`, { headers: guestHeaders(token) }, { loginRedirect: false });

export async function joinPlan(token: string, name: string): Promise<string> {
  const r = await req<{ voter_key: string; name: string }>(
    `${P}/${encodeURIComponent(token)}/join`, json('POST', { name }), { loginRedirect: false },
  );
  localStorage.setItem(keyName(token), r.voter_key);
  return r.name;
}

export const renameMe = (token: string, name: string) =>
  req<{ name: string }>(`${P}/${encodeURIComponent(token)}/me`, { ...json('PATCH', { name }), headers: guestHeaders(token) }, { loginRedirect: false });

export const guestVote = (token: string, itemId: string, value: VoteValue | null, comment?: string | null) =>
  req<PublicPlan>(
    `${P}/${encodeURIComponent(token)}/votes/${itemId}`,
    { ...json('PUT', { value, comment }), headers: guestHeaders(token) },
    { loginRedirect: false },
  );
