import type { OfferResponse } from '@/types/api';

/** Plakietka okazji z oceny backendu (Deal Score 0–100, 50 = cena typowa). */
export function dealBadge(offer: Pick<OfferResponse, 'deal_score' | 'deal_details'>): {
  label: string;
  score: number;
  tone: 'great' | 'good' | 'typical' | 'expensive';
  reason?: string;
} | null {
  const score = offer.deal_score;
  if (score === null || score === undefined) return null;
  const d = offer.deal_details ?? {};
  const tone = score >= 80 ? 'great' : score >= 62 ? 'good' : score >= 40 ? 'typical' : 'expensive';
  const fallback = { great: 'Super okazja', good: 'Dobra cena', typical: 'Cena typowa', expensive: 'Drożej niż zwykle' }[tone];
  const reason =
    d.discount_pct !== null && d.discount_pct !== undefined && d.discount_pct >= 3
      ? `${Math.round(d.discount_pct)}% taniej niż podobne`
      : d.reasons?.[0];
  return { label: d.label || fallback, score, tone, reason };
}

export const DEAL_TONE_CLASS = {
  great: 'bg-deal text-deal-foreground',
  good: 'bg-deal/70 text-deal-foreground',
  typical: 'bg-secondary text-muted-foreground',
  expensive: 'bg-notice/15 text-notice',
} as const;
