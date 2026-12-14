import type { OfferResponse } from '@/types/api';

const priceFormatter = new Intl.NumberFormat('pl-PL', {
  maximumFractionDigits: 0,
  // Po polsku 4-cyfrowe liczby domyślnie nie mają spacji ("3249"); w cenach chcemy "3 249".
  useGrouping: 'always',
});

/** "3 249 zł" (cena z API przychodzi jako string z Decimal). */
export function formatPrice(value: string | number | null | undefined, currency = 'PLN'): string {
  const n = typeof value === 'string' ? Number(value) : value;
  if (n === null || n === undefined || Number.isNaN(n)) return '–';
  const suffix = currency === 'PLN' ? 'zł' : currency;
  return `${priceFormatter.format(Math.round(n))} ${suffix}`;
}

const dayMonth = new Intl.DateTimeFormat('pl-PL', { day: 'numeric', month: 'short' });
const day = new Intl.DateTimeFormat('pl-PL', { day: 'numeric' });

function parseDate(iso: string): Date {
  // Daty z API są bez strefy ("2026-07-12"); parsujemy jako lokalne, żeby nie przesunąć dnia.
  const [y, m, d] = iso.slice(0, 10).split('-').map(Number);
  return new Date(y, m - 1, d);
}

/** "12–19 lip" albo "27 lip – 6 sie". */
export function formatDateRange(fromIso: string, toIso: string): string {
  const from = parseDate(fromIso);
  const to = parseDate(toIso);
  const short = (d: Date) => dayMonth.format(d).replace('.', '');
  if (from.getMonth() === to.getMonth() && from.getFullYear() === to.getFullYear()) {
    return `${day.format(from)}–${short(to)}`;
  }
  return `${short(from)} – ${short(to)}`;
}

export function formatNights(n: number): string {
  if (n === 1) return '1 noc';
  const lastDigit = n % 10;
  const lastTwo = n % 100;
  if (lastDigit >= 2 && lastDigit <= 4 && (lastTwo < 12 || lastTwo > 14)) return `${n} noce`;
  return `${n} nocy`;
}

export function formatPeople(adults: number, children: number, childAges?: number[] | null): string {
  const a = adults === 1 ? '1 dorosły' : `${adults} dorosłych`;
  if (!children) return a;
  const ages = childAges?.length ? ` (${childAges.join(', ')} l.)` : '';
  return `${a} + ${children === 1 ? '1 dziecko' : `${children} dzieci`}${ages}`;
}

/** Cena policzona przez biuro dla Twojej rodziny (wiek dzieci), a nie dla 2 dorosłych. */
export function isFamilyPrice(offer: { party_key?: string | null }): boolean {
  return Boolean(offer.party_key);
}

const MEALS: Record<string, { long: string; short: string }> = {
  all_inclusive: { long: 'All Inclusive', short: 'AI' },
  full_board: { long: 'Pełne wyżywienie', short: 'FB' },
  half_board: { long: 'Śniadania i kolacje', short: 'HB' },
  bed_and_breakfast: { long: 'Śniadania', short: 'BB' },
  self_catering: { long: 'Bez wyżywienia', short: 'OV' },
  unknown: { long: 'Wg programu', short: 'wg programu' },
};

export function mealLabel(meal: string, variant: 'long' | 'short' = 'long'): string {
  return MEALS[meal]?.[variant] ?? meal;
}

const PROVIDERS: Record<string, string> = {
  itaka: 'Itaka',
  tui: 'TUI',
  rainbow: 'Rainbow',
  wakacje_pl: 'Wakacje.pl',
  exim: 'Exim Tours',
  grecos: 'Grecos',
  anex: 'Anex Tour',
};

export function providerLabel(provider: string): string {
  return PROVIDERS[provider] ?? provider;
}

/** "w Itace", "w TUI" – do przycisku "Otwórz w ...". */
export function providerLocative(provider: string): string {
  const map: Record<string, string> = { itaka: 'Itace', tui: 'TUI', rainbow: 'Rainbow', wakacje_pl: 'Wakacje.pl', exim: 'Exim Tours', grecos: 'Grecosie', anex: 'Anex Tour' };
  return map[provider] ?? providerLabel(provider);
}

export function transportLabel(transport: string): string {
  const map: Record<string, string> = {
    flight: 'samolot',
    plane: 'samolot',
    bus: 'autokar',
    train: 'pociąg',
    self_transport: 'dojazd własny',
    own: 'dojazd własny',
  };
  return map[transport?.toLowerCase()] ?? transport;
}

export function placeLabel(offer: Pick<OfferResponse, 'country' | 'region' | 'city'>): string {
  return [offer.country, offer.city || offer.region].filter(Boolean).join(' · ');
}

/** Ocena gości w skali 0–10, np. "8,6/10". */
export function formatRating(rating: number | null): string | null {
  if (rating === null || rating === undefined) return null;
  return `${rating.toLocaleString('pl-PL', { maximumFractionDigits: 1 })}/10`;
}

const relative = new Intl.RelativeTimeFormat('pl-PL', { numeric: 'auto' });

export function formatAgo(iso: string, now = Date.now()): string {
  const diffMin = Math.round((new Date(iso).getTime() - now) / 60_000);
  if (Math.abs(diffMin) < 60) return relative.format(diffMin, 'minute');
  const diffH = Math.round(diffMin / 60);
  if (Math.abs(diffH) < 24) return relative.format(diffH, 'hour');
  return relative.format(Math.round(diffH / 24), 'day');
}
