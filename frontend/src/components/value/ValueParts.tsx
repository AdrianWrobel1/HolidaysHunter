'use client';

import {
  ChartNoAxesColumn,
  Clock,
  Lock,
  Moon,
  PlaneTakeoff,
  ThumbsDown,
  TriangleAlert,
  UtensilsCrossed,
  type LucideIcon,
} from 'lucide-react';

import { cn } from '@/lib/utils';
import { priceAge, useNow, valueText, type PriceAge } from '@/lib/value';
import type { OfferResponse, OfferWarning } from '@/types/api';

/**
 * Duża liczba "ile taniej niż zwykle" (odpowiednik EV). Zawsze w tym samym miejscu karty
 * i w tym samym kolorze. Przy starej cenie liczba jest zablokowana, jak stary kurs.
 */
export function ValueHero({
  value,
  age,
  size = 'md',
  className,
}: {
  value: OfferResponse['value'];
  age: PriceAge | null;
  size?: 'sm' | 'md' | 'lg';
  className?: string;
}) {
  const big = size === 'lg' ? 'text-4xl' : size === 'md' ? 'text-[26px]' : 'text-xl';
  const sub = size === 'lg' ? 'text-sm' : 'text-xs';
  if (!value) {
    return (
      <div className={cn('flex flex-col leading-tight', className)}>
        <span className={cn('font-bold text-muted-foreground', big)}>—</span>
        <span className={cn('text-muted-foreground', sub)}>za mało danych do porównania</span>
      </div>
    );
  }
  const t = valueText(value);
  const locked = !!age?.stale;
  return (
    <div
      className={cn('relative flex flex-col leading-tight', className)}
      title={locked ? 'Cena jest stara, więc wartość okazji jest zablokowana. Sprawdź aktualną cenę u biura.' : undefined}
    >
      <span
        className={cn(
          'tabular flex items-center gap-1.5 font-extrabold tracking-tight',
          big,
          locked ? 'text-muted-foreground/60 line-through decoration-2' : t.tone === 'good' ? 'text-value' : t.tone === 'bad' ? 'text-notice' : 'text-foreground',
        )}
      >
        {t.big}
        {locked && <Lock className={size === 'lg' ? 'size-6' : 'size-4'} aria-label="zablokowane" />}
      </span>
      <span className={cn('font-semibold', sub, locked ? 'text-muted-foreground' : t.tone === 'good' ? 'text-value' : 'text-muted-foreground')}>
        {locked ? 'cena do sprawdzenia' : size === 'sm' ? t.sub.replace(' niż zwykle', '') : t.sub}
      </span>
    </div>
  );
}

/** Jedna linijka dowodu: "Zwykle 1 520 zł · najniżej w 90 dni". */
export function ProofLine({ value, className }: { value: OfferResponse['value']; className?: string }) {
  if (!value) return null;
  return <p className={cn('tabular truncate text-xs text-muted-foreground', className)}>{value.proof}</p>;
}

/** "Sprawdzone 4 min temu"; stara cena na pomarańczowo z kłódką. */
export function PriceAgeLabel({ age, className }: { age: PriceAge | null; className?: string }) {
  if (!age) return null;
  return (
    <span
      className={cn('inline-flex items-center gap-1 text-[11px]', age.stale ? 'font-semibold text-notice' : 'text-muted-foreground', className)}
      title={age.stale ? 'Cena dawno nie była sprawdzana. Może już być inna.' : undefined}
    >
      {age.stale ? <Lock className="size-3" aria-hidden="true" /> : <Clock className="size-3" aria-hidden="true" />}
      {age.label}
    </span>
  );
}

const ICONS: Record<string, LucideIcon> = {
  other_airport: PlaneTakeoff,
  night_flight: Moon,
  night_return: Moon,
  late_outbound: Clock,
  early_return: Clock,
  no_board: UtensilsCrossed,
  board_unknown: UtensilsCrossed,
  low_rating: ThumbsDown,
  few_comparables: ChartNoAxesColumn,
};

/** Ostrzeżenia jako małe ikonki z dymkiem (najechanie albo fokus). */
export function WarningIcons({ warnings, className }: { warnings: OfferWarning[]; className?: string }) {
  if (!warnings.length) return null;
  return (
    <ul className={cn('flex items-center gap-1', className)} aria-label="Ostrzeżenia">
      {warnings.map((w) => {
        const Icon = ICONS[w.code] ?? TriangleAlert;
        return (
          <li key={w.code + w.label} className="group/warn relative">
            <span
              tabIndex={0}
              role="img"
              aria-label={w.label}
              title={w.label}
              className="flex size-6 items-center justify-center rounded-full bg-notice/12 text-notice outline-none focus-visible:ring-2 focus-visible:ring-ring"
            >
              <Icon className="size-3.5" aria-hidden="true" />
            </span>
            <span
              role="tooltip"
              className="pointer-events-none absolute bottom-full left-1/2 z-20 mb-1.5 hidden w-max max-w-56 -translate-x-1/2 rounded-md bg-foreground px-2 py-1 text-[11px] font-medium text-background shadow-md group-hover/warn:block group-focus-within/warn:block"
            >
              {w.label}
            </span>
          </li>
        );
      })}
    </ul>
  );
}

/** Pełne ostrzeżenia tekstem (szczegóły oferty, gdzie jest miejsce). */
export function WarningList({ warnings }: { warnings: OfferWarning[] }) {
  if (!warnings.length) return null;
  return (
    <ul className="flex flex-wrap gap-1.5">
      {warnings.map((w) => {
        const Icon = ICONS[w.code] ?? TriangleAlert;
        return (
          <li key={w.code + w.label} className="inline-flex items-center gap-1.5 rounded-full bg-notice/12 px-2.5 py-1 text-xs font-medium text-notice">
            <Icon className="size-3.5" aria-hidden="true" />
            {w.label}
          </li>
        );
      })}
    </ul>
  );
}

/** Wiek ceny dla oferty (odświeżany co minutę). */
export function useOfferAge(offer: Pick<OfferResponse, 'last_seen_at'>, maxAgeHours: number): PriceAge | null {
  const now = useNow();
  return priceAge(offer.last_seen_at, maxAgeHours, now);
}
