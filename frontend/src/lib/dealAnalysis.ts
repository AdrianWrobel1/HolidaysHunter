import type { PriceHistoryResponse } from '@/types/api';

/**
 * Proste, sprawdzalne liczby do "dlaczego okazja", liczone z prawdziwych ofert.
 * Tymczasowo po stronie frontendu; docelowo przejmie to jeden silnik oceny w backendzie (Faza 3).
 */

export const MIN_SIMILAR = 5;

export interface SimilarComparison {
  count: number;
  min: number;
  max: number;
  median: number;
  /** Różnica względem mediany w %, ujemna = taniej. */
  diffPct: number;
}

export function median(values: number[]): number {
  const s = [...values].sort((a, b) => a - b);
  const mid = Math.floor(s.length / 2);
  return s.length % 2 ? s[mid] : (s[mid - 1] + s[mid]) / 2;
}

export function compareToSimilar(price: number, similarPrices: number[]): SimilarComparison | null {
  const prices = similarPrices.filter((p) => Number.isFinite(p) && p > 0);
  if (prices.length < MIN_SIMILAR) return null;
  const m = median(prices);
  return {
    count: prices.length,
    min: Math.min(...prices, price),
    max: Math.max(...prices, price),
    median: m,
    diffPct: Math.round(((price - m) / m) * 100),
  };
}

export interface PriceTrend {
  first: number;
  current: number;
  changePct: number;
  dropsLast7Days: number;
}

export function priceTrend(history: PriceHistoryResponse[], now = Date.now()): PriceTrend | null {
  if (history.length < 2) return null;
  const sorted = [...history].sort((a, b) => a.recorded_at.localeCompare(b.recorded_at));
  const prices = sorted.map((h) => Number(h.price_per_person));
  const weekAgo = now - 7 * 24 * 3600_000;
  let drops = 0;
  for (let i = 1; i < sorted.length; i++) {
    if (prices[i] < prices[i - 1] && new Date(sorted[i].recorded_at).getTime() >= weekAgo) drops++;
  }
  const first = prices[0];
  const current = prices[prices.length - 1];
  return { first, current, changePct: first ? Math.round(((current - first) / first) * 100) : 0, dropsLast7Days: drops };
}

const times = (n: number) => (n === 1 ? 'raz' : `${n} razy`);

/** Jedno-dwa zdania wyjaśnienia; pusty tekst, gdy nie ma czego powiedzieć. */
export function explainDeal(cmp: SimilarComparison | null, trend: PriceTrend | null, similarLabel: string): string {
  const parts: string[] = [];
  if (cmp) {
    if (cmp.diffPct <= -3) parts.push(`${Math.abs(cmp.diffPct)}% taniej niż mediana ${cmp.count} podobnych ofert (${similarLabel}).`);
    else if (cmp.diffPct >= 3) parts.push(`${cmp.diffPct}% drożej niż mediana ${cmp.count} podobnych ofert (${similarLabel}).`);
    else parts.push(`Cena typowa: blisko mediany ${cmp.count} podobnych ofert (${similarLabel}).`);
  }
  if (trend?.dropsLast7Days) parts.push(`Cena spadła ${times(trend.dropsLast7Days)} w tym tygodniu.`);
  else if (trend && trend.changePct <= -3) parts.push(`Od pierwszego sprawdzenia cena spadła o ${Math.abs(trend.changePct)}%.`);
  else if (trend && trend.changePct >= 3) parts.push(`Od pierwszego sprawdzenia cena wzrosła o ${trend.changePct}%.`);
  return parts.join(' ');
}
