'use client';

import Link from 'next/link';
import { AlertTriangle, Info, TrendingDown } from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { formatPrice, formatRating, providerLabel } from '@/lib/format';
import { beachText, TAG_BY_CODE, transferText } from '@/lib/hotelInfo';
import { barTone, hotelHref, scoreTone, type RankedHotel, type ScorePart } from '@/lib/hotelRanking';
import { cn } from '@/lib/utils';

export function ScoreBadge({ score, label, size = 'md' }: { score: number; label?: string; size?: 'sm' | 'md' | 'lg' }) {
  return (
    <div className="flex items-center gap-2">
      <span
        className={cn(
          'tabular inline-flex items-center justify-center rounded-xl font-bold',
          scoreTone(score),
          size === 'lg' ? 'size-14 text-2xl' : size === 'sm' ? 'size-9 text-sm' : 'size-11 text-lg',
        )}
        aria-label={`Ocena HolidaysHunter ${score} na 100`}
      >
        {score}
      </span>
      {label && (
        <span className="flex flex-col leading-tight">
          <span className="text-sm font-semibold">{label}</span>
          <span className="text-[11px] text-muted-foreground">ocena HH / 100</span>
        </span>
      )}
    </div>
  );
}

export function PartBars({ parts, explain = false }: { parts: ScorePart[]; explain?: boolean }) {
  return (
    <ul className="flex flex-col gap-2">
      {parts.map((p) => (
        <li key={p.key} className="flex flex-col gap-1">
          <div className="flex items-center gap-2 text-xs">
            <span className="w-36 shrink-0 font-medium">{p.label}</span>
            <span className="relative h-2 flex-1 overflow-hidden rounded-full bg-secondary">
              <span className={cn('absolute inset-y-0 left-0 rounded-full', barTone(p.score))} style={{ width: `${p.score}%` }} />
            </span>
            <span className="tabular w-8 text-right font-semibold">{p.score}</span>
            {explain && <span className="hidden w-10 text-right text-[11px] text-muted-foreground sm:inline">{p.weight}%</span>}
          </div>
          {explain && <p className="pl-0 text-xs text-muted-foreground sm:pl-38">{p.why}</p>}
        </li>
      ))}
    </ul>
  );
}

export function Warnings({ items, max }: { items: RankedHotel['warnings']; max?: number }) {
  const list = max ? items.slice(0, max) : items;
  if (!list.length) return null;
  return (
    <ul className="flex flex-col gap-1">
      {list.map((w) => (
        <li
          key={w.code + w.text}
          className={cn('flex items-start gap-1.5 text-xs', w.level === 'warn' ? 'text-amber-700 dark:text-amber-400' : 'text-muted-foreground')}
        >
          {w.code === 'rating_drop' ? (
            <TrendingDown className="mt-px size-3.5 shrink-0" aria-hidden="true" />
          ) : w.level === 'warn' ? (
            <AlertTriangle className="mt-px size-3.5 shrink-0" aria-hidden="true" />
          ) : (
            <Info className="mt-px size-3.5 shrink-0" aria-hidden="true" />
          )}
          <span>{w.text}</span>
        </li>
      ))}
      {max && items.length > max && <li className="text-xs text-muted-foreground">+{items.length - max} więcej na stronie hotelu</li>}
    </ul>
  );
}

/** Karta hotelu w rankingu: miejsce, ocena HH, opinie, cena od, położenie, plusy i uwagi. */
export function HotelRankCard({ h, position, showCountryRank = true }: { h: RankedHotel; position?: number; showCountryRank?: boolean }) {
  const beach = beachText(h.beach_m) ?? (h.tags.includes('przy_plazy') ? 'przy plaży (wg biura)' : null);
  const transfer = transferText(h.transfer_min);
  return (
    <Link
      href={hotelHref(h)}
      className="group grid grid-cols-[96px_minmax(0,1fr)] gap-3 rounded-2xl border border-border bg-card p-3 transition-colors hover:border-foreground/30 sm:grid-cols-[180px_minmax(0,1fr)_auto] sm:gap-4"
    >
      <div className="relative">
        <OfferImage src={h.image_url} alt={h.name} className="h-24 w-24 rounded-xl sm:h-full sm:min-h-32 sm:w-full" />
        {position !== undefined && (
          <span className="tabular absolute left-1.5 top-1.5 rounded-lg bg-background/90 px-1.5 py-0.5 text-xs font-bold shadow">#{position}</span>
        )}
      </div>
      <div className="flex min-w-0 flex-col gap-1.5">
        <p className="truncate text-xs text-muted-foreground">
          {[h.country, h.region, h.city].filter(Boolean).join(' · ')}
        </p>
        <h3 className="text-base font-bold leading-tight group-hover:underline">
          {h.name} {h.stars ? <span className="text-sm font-medium text-amber-500">{'★'.repeat(Math.round(h.stars))}</span> : null}
        </h3>
        <p className="text-xs text-foreground/80">
          {h.rating !== null ? (
            <>
              Goście: <b>{formatRating(h.rating)}</b>
              {h.review_count ? ` (${h.review_count.toLocaleString('pl-PL')} opinii)` : ''}
            </>
          ) : (
            'Brak ocen gości'
          )}
          {showCountryRank && ` · #${h.rank_country} w kraju ${h.country}`}
          {h.rank_region && h.region ? ` · #${h.rank_region} w regionie` : ''}
        </p>
        <div className="flex flex-wrap gap-1">
          {beach && <span className="rounded-full bg-secondary px-2 py-0.5 text-[11px]">🏖️ {beach}</span>}
          {transfer && <span className="rounded-full bg-secondary px-2 py-0.5 text-[11px]">🚌 {transfer}</span>}
          {h.tags
            .filter((t) => t !== 'przy_plazy')
            .slice(0, 3)
            .map((t) => (
              <span key={t} className="rounded-full bg-secondary px-2 py-0.5 text-[11px]">
                {TAG_BY_CODE[t]?.icon} {TAG_BY_CODE[t]?.short ?? t}
              </span>
            ))}
        </div>
        {h.highlights.length > 0 && <p className="text-xs text-emerald-700 dark:text-emerald-400">✓ {h.highlights.slice(0, 3).join(' · ')}</p>}
        <Warnings items={h.warnings.filter((w) => w.level === 'warn')} max={2} />
        <div className="mt-1 hidden max-w-md sm:block">
          <PartBars parts={h.parts} />
        </div>
      </div>
      <div className="col-span-2 flex items-center justify-between gap-3 border-t border-border pt-2 sm:col-span-1 sm:flex-col sm:items-end sm:justify-between sm:border-0 sm:pt-0">
        <ScoreBadge score={h.score} label={h.score_label} />
        <div className="text-right">
          <p className="text-[11px] text-muted-foreground">od / os.</p>
          <p className="tabular text-lg font-bold">{formatPrice(h.min_pp)}</p>
          <p className="text-[11px] text-muted-foreground">
            {h.offers} {h.offers === 1 ? 'oferta' : 'ofert'} · {h.providers.map(providerLabel).join(', ')}
          </p>
          {h.best_deal !== null && h.best_deal >= 70 && (
            <p className="text-[11px] font-semibold text-primary">🔥 okazja: Deal Score {h.best_deal}</p>
          )}
        </div>
      </div>
    </Link>
  );
}

export function HotelRankCardSkeleton() {
  return <div className="h-40 animate-pulse rounded-2xl border border-border bg-card" />;
}
