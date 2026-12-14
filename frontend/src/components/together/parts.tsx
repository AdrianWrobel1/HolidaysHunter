'use client';

import { ArrowUpRight, Crown, PartyPopper, Scale, Trophy, Users } from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { formatDateRange, formatNights, formatPrice, formatRating, mealLabel, providerLabel } from '@/lib/format';
import { VOTES, voteEmoji, type Favourite, type ItemView, type PlanItem, type PlanVote, type VoteValue } from '@/lib/together';
import { cn } from '@/lib/utils';

export function placeOf(v: Pick<ItemView, 'country' | 'region' | 'city'>) {
  return [v.country, v.city || v.region].filter(Boolean).join(' · ');
}

/** Cena za osobę i za wszystkich, z ewentualną zmianą od dodania do wyboru. */
export function ItemPrice({ view, size = 'md', className }: { view: ItemView; size?: 'md' | 'lg'; className?: string }) {
  const people = view.adults + view.children;
  const change = view.price_change_pp;
  return (
    <div className={cn('tabular text-right leading-tight', className)}>
      <span className={cn('font-bold', size === 'lg' ? 'text-2xl' : 'text-lg')}>{formatPrice(view.price_pp)}</span>
      <span className="text-xs text-muted-foreground"> / os.</span>
      <div className="text-[11px] text-muted-foreground">
        {formatPrice(view.price_total)} za {people} os.
      </div>
      {change ? (
        <div className={cn('text-[11px] font-semibold', change < 0 ? 'text-value' : 'text-notice')}>
          {change < 0 ? `▼ taniej o ${formatPrice(-change)}` : `▲ drożej o ${formatPrice(change)}`} od dodania
        </div>
      ) : null}
    </div>
  );
}

/** Najważniejsze fakty o ofercie (dla gościa nie ma nic więcej, więc wszystko jest tutaj). */
export function ItemFacts({ view, className }: { view: ItemView; className?: string }) {
  const rating = formatRating(view.hotel_rating);
  const stars = view.hotel_stars ? `${view.hotel_stars}★` : null;
  return (
    <div className={cn('flex min-w-0 flex-col gap-0.5', className)}>
      <h3 className="text-[15px] font-semibold leading-snug">
        {view.hotel_name}{' '}
        <span className="text-xs font-medium text-muted-foreground">{[stars, rating].filter(Boolean).join(' · ')}</span>
      </h3>
      <p className="truncate text-xs text-muted-foreground">
        {placeOf(view)} · {providerLabel(view.provider)}
      </p>
      <p className="text-xs text-foreground/80">
        {formatDateRange(view.departure_date, view.return_date)} · {formatNights(view.nights)} · {mealLabel(view.meal_type)} · z{' '}
        {view.departure_airport}
        {view.outbound_time ? ` (${view.outbound_time})` : ''}
      </p>
    </div>
  );
}

export function ValuePill({ pct, className }: { pct: number | null | undefined; className?: string }) {
  if (pct === null || pct === undefined || pct < 5) return null;
  return (
    <span className={cn('inline-flex items-center rounded-full bg-value px-2 py-0.5 text-xs font-bold text-white shadow-sm dark:text-black', className)}>
      −{Math.round(pct)}% niż zwykle
    </span>
  );
}

export function AgencyLink({ view, className }: { view: ItemView; className?: string }) {
  if (!view.offer_url) return null;
  return (
    <a
      href={view.offer_url}
      target="_blank"
      rel="noopener noreferrer"
      className={cn('inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline', className)}
    >
      Zobacz w {providerLabel(view.provider)} <ArrowUpRight className="size-3.5" aria-hidden="true" />
    </a>
  );
}

/** Trzy przyciski głosu. Ponowne kliknięcia tego samego cofa głos. */
export function VoteButtons({
  value,
  onVote,
  disabled,
  size = 'md',
  className,
}: {
  value: VoteValue | null | undefined;
  onVote: (v: VoteValue | null) => void;
  disabled?: boolean;
  size?: 'sm' | 'md' | 'lg';
  className?: string;
}) {
  return (
    <div className={cn('grid grid-cols-3 gap-2', className)} role="group" aria-label="Twój głos">
      {VOTES.map((v) => {
        const on = value === v.value;
        return (
          <button
            key={v.value}
            type="button"
            disabled={disabled}
            aria-pressed={on}
            onClick={() => onVote(on ? null : v.value)}
            className={cn(
              'flex items-center justify-center gap-1.5 rounded-xl border font-semibold transition-all disabled:opacity-50',
              size === 'sm' ? 'h-9 text-xs' : size === 'lg' ? 'h-14 text-base' : 'h-11 text-sm',
              on
                ? v.value === -1
                  ? 'border-rose-500 bg-rose-500 text-white'
                  : v.value === 1
                    ? 'border-emerald-600 bg-emerald-600 text-white'
                    : 'border-pink-500 bg-pink-500 text-white'
                : 'border-input bg-card hover:bg-secondary',
            )}
          >
            <span aria-hidden="true" className={size === 'lg' ? 'text-xl' : ''}>
              {v.emoji}
            </span>
            {size === 'md' ? v.label : v.short}
          </button>
        );
      })}
    </div>
  );
}

function initials(name: string) {
  return name
    .split(/\s+/)
    .map((p) => p[0])
    .join('')
    .slice(0, 2)
    .toUpperCase();
}

/** Kto jak zagłosował, z komentarzami. */
export function VoteList({ votes, missing, className }: { votes: PlanVote[]; missing?: string[]; className?: string }) {
  if (!votes.length && !missing?.length) return null;
  return (
    <ul className={cn('flex flex-col gap-1', className)}>
      {votes.map((v) => (
        <li key={v.voter_id} className="flex items-start gap-2 text-xs">
          <span className="flex size-6 flex-none items-center justify-center rounded-full bg-secondary text-[10px] font-bold">
            {initials(v.name)}
          </span>
          <span className="pt-1">
            <span className="font-semibold">{v.name}</span> {voteEmoji(v.value)} <span className="text-muted-foreground">{v.label}</span>
            {v.comment && <span className="block text-foreground/80">„{v.comment}”</span>}
          </span>
        </li>
      ))}
      {missing?.map((name) => (
        <li key={name} className="flex items-center gap-2 text-xs text-muted-foreground">
          <span className="flex size-6 flex-none items-center justify-center rounded-full border border-dashed border-border text-[10px]">
            {initials(name)}
          </span>
          {name} jeszcze nie ocenił(a)
        </li>
      ))}
    </ul>
  );
}

export function TallyChips({ item, className }: { item: PlanItem; className?: string }) {
  const t = item.tally;
  return (
    <div className={cn('flex flex-wrap items-center gap-1.5 text-xs', className)}>
      {t.match && (
        <span className="inline-flex items-center gap-1 rounded-full bg-emerald-600 px-2 py-0.5 font-bold text-white">
          <Users className="size-3" aria-hidden="true" /> Wszyscy na tak
        </span>
      )}
      {t.veto && <span className="rounded-full bg-rose-100 px-2 py-0.5 font-semibold text-rose-700 dark:bg-rose-950 dark:text-rose-300">Ktoś jest przeciw</span>}
      <span className="rounded-full bg-secondary px-2 py-0.5 tabular">❤️ {t.love}</span>
      <span className="rounded-full bg-secondary px-2 py-0.5 tabular">👍 {t.yes}</span>
      <span className="rounded-full bg-secondary px-2 py-0.5 tabular">👎 {t.no}</span>
    </div>
  );
}

const FAV_STYLE: Record<Favourite['state'], { icon: typeof Trophy; cls: string }> = {
  agreed: { icon: PartyPopper, cls: 'border-emerald-500/40 bg-emerald-50 text-emerald-900 dark:bg-emerald-950/60 dark:text-emerald-100' },
  leading: { icon: Crown, cls: 'border-primary/30 bg-accent text-accent-foreground' },
  split: { icon: Scale, cls: 'border-notice/40 bg-orange-50 text-orange-900 dark:bg-orange-950/50 dark:text-orange-100' },
  waiting: { icon: Users, cls: 'border-border bg-card' },
  empty: { icon: Users, cls: 'border-border bg-card' },
};

/** Wspólny faworyt: duży baner ze zdjęciem zwycięzcy. */
export function FavouriteBanner({
  fav,
  item,
  chosen,
  children,
}: {
  fav: Favourite;
  item?: PlanItem;
  chosen?: PlanItem;
  children?: React.ReactNode;
}) {
  if (chosen) {
    return (
      <section className="flex flex-col overflow-hidden rounded-2xl border border-emerald-500/40 bg-emerald-50 text-emerald-950 sm:flex-row dark:bg-emerald-950/60 dark:text-emerald-50">
        <OfferImage src={chosen.view.image_url} alt={chosen.view.hotel_name} className="h-40 w-full sm:h-auto sm:max-h-52 sm:w-56" />
        <div className="flex flex-1 flex-col gap-1.5 p-4">
          <p className="flex items-center gap-1.5 text-xs font-bold uppercase tracking-wider">
            <Trophy className="size-4" aria-hidden="true" /> Wybrane!
          </p>
          <ItemFacts view={chosen.view} />
          <div className="mt-1 flex flex-wrap items-center gap-3">
            <ItemPrice view={chosen.view} className="text-left" />
            <AgencyLink view={chosen.view} />
          </div>
          {children}
        </div>
      </section>
    );
  }
  const { icon: Icon, cls } = FAV_STYLE[fav.state];
  const showItem = item && (fav.state === 'agreed' || fav.state === 'leading');
  return (
    <section className={cn('flex flex-col overflow-hidden rounded-2xl border sm:flex-row', cls)} aria-live="polite">
      {showItem && <OfferImage src={item.view.image_url} alt={item.view.hotel_name} className="h-36 w-full sm:h-auto sm:max-h-44 sm:w-48" />}
      <div className="flex flex-1 flex-col gap-1 p-4">
        <p className="flex items-center gap-2 text-lg font-bold leading-tight">
          <Icon className="size-5 flex-none" aria-hidden="true" />
          {fav.headline}
        </p>
        <p className="text-sm opacity-85">{fav.detail}</p>
        {showItem && (
          <div className="mt-1 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm">
            <span className="font-semibold tabular">{formatPrice(item.view.price_pp)} / os.</span>
            <span className="opacity-80">
              {formatDateRange(item.view.departure_date, item.view.return_date)} · {formatNights(item.view.nights)}
            </span>
            <AgencyLink view={item.view} />
          </div>
        )}
        {children}
      </div>
    </section>
  );
}
