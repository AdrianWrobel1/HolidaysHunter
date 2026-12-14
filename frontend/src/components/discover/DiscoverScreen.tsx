'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useCallback, useEffect, useRef, useState } from 'react';
import { Check, Heart, Info, RotateCcw, Sparkles, ThumbsDown, ThumbsUp, Users, X } from 'lucide-react';

import { OfferListCard } from '@/components/offers/OfferListCard';
import { OfferImage } from '@/components/offers/OfferImage';
import { Button } from '@/components/ui/button';
import {
  fetchLiked,
  fetchQueue,
  fetchTaste,
  resetTaste,
  sendSwipe,
  undoSwipe,
  unlike,
  type DiscoverCard,
  type SwipeDecision,
} from '@/lib/discover';
import { formatDateRange, formatNights, formatPrice, formatRating, mealLabel, placeLabel } from '@/lib/format';
import { useSearchProfiles } from '@/lib/searchProfiles';
import { createPlan } from '@/lib/together';
import { cn } from '@/lib/utils';
import { useUserPreferences } from '@/lib/value';
import { SwipeDeck, type SwipeDeckHandle, type SwipeDir } from './SwipeDeck';

const DIR: Record<SwipeDir, SwipeDecision> = { left: 'nope', right: 'like', up: 'love' };
type Tab = 'cards' | 'liked' | 'taste';

function SwipeCardView({ card, learning }: { card: DiscoverCard; learning: number }) {
  const o = card.offer;
  const pct = o.value?.pct;
  const stars = o.hotel_stars ? `${o.hotel_stars}★` : null;
  const rating = formatRating(o.hotel_rating);
  return (
    <article className="relative size-full overflow-hidden rounded-3xl bg-stone-900 shadow-xl">
      <OfferImage src={o.image_url} alt={o.hotel_name} className="pointer-events-none absolute inset-0 size-full" />
      <div className="pointer-events-none absolute inset-0 bg-gradient-to-t from-black/90 via-black/30 to-transparent" />
      <div className="absolute inset-x-3 top-3 flex items-start justify-between gap-2">
        {pct !== undefined && pct !== null && pct >= 5 ? (
          <span className="rounded-full bg-value px-3 py-1 text-base font-black text-white shadow dark:text-black">−{Math.round(pct)}%</span>
        ) : (
          <span />
        )}
        {card.explore ? (
          <span className="flex items-center gap-1 rounded-full bg-white/90 px-2.5 py-1 text-xs font-bold text-stone-900">
            <Sparkles className="size-3.5" /> Coś nowego
          </span>
        ) : learning >= 20 ? (
          <span className="rounded-full bg-white/90 px-2.5 py-1 text-xs font-bold text-stone-900">Pasuje w {card.match}%</span>
        ) : null}
      </div>
      <div className="absolute inset-x-0 bottom-0 flex flex-col gap-2 p-4 text-white">
        <div className="flex items-end justify-between gap-3">
          <div className="min-w-0">
            <h3 className="text-xl font-bold leading-tight drop-shadow">{o.hotel_name}</h3>
            <p className="text-sm text-white/85">
              {[stars, rating].filter(Boolean).join(' · ')}
              {(stars || rating) && ' · '}
              {placeLabel(o)}
            </p>
          </div>
          <div className="flex-none text-right leading-tight">
            <div className="text-2xl font-black tabular">{formatPrice(o.price_per_person)}</div>
            <div className="text-[11px] text-white/75">/ os. · {formatPrice(o.price_total)} razem</div>
          </div>
        </div>
        <p className="text-sm text-white/90">
          {formatDateRange(o.departure_date, o.return_date)} · {formatNights(o.duration_nights)} · {mealLabel(o.meal_type)} · z {o.departure_airport || o.departure_city}
        </p>
        {card.why.length > 0 && (
          <ul className="flex flex-wrap gap-1.5">
            {card.why.slice(0, 3).map((w) => (
              <li key={w} className="rounded-full bg-white/15 px-2.5 py-1 text-xs font-medium backdrop-blur">
                {w}
              </li>
            ))}
          </ul>
        )}
        <Link
          href={`/oferta/${o.id}`}
          className="inline-flex w-fit items-center gap-1 rounded-full bg-white/15 px-3 py-1.5 text-xs font-semibold backdrop-blur hover:bg-white/25"
        >
          <Info className="size-3.5" /> Szczegóły oferty
        </Link>
      </div>
    </article>
  );
}

function CardsTab() {
  const qc = useQueryClient();
  const [mode, setMode] = useState<'surprise' | 'mine'>('surprise');
  const [cards, setCards] = useState<DiscoverCard[]>([]);
  const [meta, setMeta] = useState<{ swipes: number; learning: number; filters: string[]; pool: number } | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [toast, setToast] = useState<string | null>(null);
  const shown = useRef<string[]>([]);
  const history = useRef<DiscoverCard[]>([]);
  const fetching = useRef(false);
  const deck = useRef<SwipeDeckHandle>(null);

  const loadMore = useCallback(
    async (reset = false) => {
      if (fetching.current) return;
      fetching.current = true;
      try {
        if (reset) shown.current = [];
        const q = await fetchQueue(mode, shown.current);
        shown.current.push(...q.cards.map((c) => c.offer.id));
        setCards((prev) => {
          const base = reset ? [] : prev;
          const have = new Set(base.map((c) => c.offer.id));
          return [...base, ...q.cards.filter((c) => !have.has(c.offer.id))];
        });
        setMeta({ swipes: q.swipes, learning: q.learning_pct, filters: q.filters, pool: q.pool });
        setError(null);
      } catch (e) {
        setError((e as Error).message);
      } finally {
        fetching.current = false;
        setLoading(false);
      }
    },
    [mode],
  );

  useEffect(() => {
    loadMore(true);
  }, [loadMore]);

  useEffect(() => {
    if (!loading && cards.length > 0 && cards.length < 4) loadMore();
  }, [cards.length, loading, loadMore]);

  const flash = (t: string) => {
    setToast(t);
    window.setTimeout(() => setToast(null), 2200);
  };

  const onSwipe = async (card: DiscoverCard, dir: SwipeDir) => {
    const decision = DIR[dir];
    setCards((prev) => prev.filter((c) => c.offer.id !== card.offer.id));
    history.current.push(card);
    try {
      const r = await sendSwipe(card.offer.id, decision);
      setMeta((m) => (m ? { ...m, swipes: r.swipes, learning: r.learning_pct } : m));
      if (decision === 'love') {
        flash('❤️ Dodano do Obserwowanych — dostaniesz alert, gdy stanieje');
        qc.invalidateQueries({ queryKey: ['watchlist'] });
      } else if (decision === 'like') flash('👍 Zapisano w Polubionych');
      qc.invalidateQueries({ queryKey: ['discover'] });
    } catch (e) {
      setError((e as Error).message);
    }
  };

  const undo = useMutation({
    mutationFn: undoSwipe,
    onSuccess: (r) => {
      const last = history.current.pop();
      const card = last && last.offer.id === r.offer?.id ? last : r.offer ? { offer: r.offer, match: 50, explore: false, why: [] } : null;
      if (card) setCards((prev) => [card, ...prev.filter((c) => c.offer.id !== card.offer.id)]);
      setMeta((m) => (m ? { ...m, swipes: Math.max(0, m.swipes - 1) } : m));
      qc.invalidateQueries({ queryKey: ['discover'] });
      qc.invalidateQueries({ queryKey: ['watchlist'] });
    },
  });

  const learning = meta?.learning ?? 0;
  return (
    <div className="mx-auto flex w-full max-w-md flex-col gap-2.5">
      <div className="flex items-center gap-1.5">
        {(['surprise', 'mine'] as const).map((m) => (
          <button
            key={m}
            type="button"
            onClick={() => {
              if (m === mode) return;
              setLoading(true);
              setCards([]);
              setMode(m);
            }}
            aria-pressed={mode === m}
            className={cn('h-8 rounded-full border px-3 text-[13px] font-medium', mode === m ? 'border-foreground bg-foreground text-background' : 'border-input bg-card')}
          >
            {m === 'surprise' ? '✨ Zaskocz mnie' : 'Moje kierunki'}
          </button>
        ))}
        <span
          className="ml-auto text-right text-[11px] leading-tight text-muted-foreground"
          title={`Ocenione karty: ${meta?.swipes ?? 0}. Im więcej, tym lepiej dobieram oferty.`}
        >
          {learning >= 100 ? 'Znam Twój gust' : 'Uczę się gustu'}
          <span className="block font-semibold tabular text-foreground">{learning}%</span>
        </span>
      </div>
      <div className="h-1 overflow-hidden rounded-full bg-secondary" aria-hidden="true">
        <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${learning}%` }} />
      </div>
      {meta?.filters.length ? (
        <p className="-mt-1 hidden text-[11px] text-muted-foreground sm:block">
          {meta.filters.join(' · ')} ·{' '}
          <Link href="/profil" className="font-semibold text-primary hover:underline">
            zmień w Profilu
          </Link>
        </p>
      ) : null}

      <div className="relative h-[clamp(300px,calc(100dvh_-_290px),620px)] lg:h-[clamp(420px,calc(100dvh_-_300px),640px)]">
        {loading ? (
          <div className="size-full animate-pulse rounded-3xl bg-card" />
        ) : cards.length ? (
          <SwipeDeck
            ref={deck}
            items={cards}
            getKey={(c) => c.offer.id}
            className="size-full"
            labels={{ left: 'NIE', right: 'TAK', up: '❤️ OBSERWUJ' }}
            renderCard={(c) => <SwipeCardView card={c} learning={learning} />}
            onSwipe={onSwipe}
          />
        ) : (
          <div className="flex size-full flex-col items-center justify-center gap-3 rounded-3xl border border-dashed border-border p-6 text-center">
            <Sparkles className="size-8 text-primary" aria-hidden="true" />
            <p className="font-semibold">To na razie wszystko</p>
            <p className="text-sm text-muted-foreground">
              {mode === 'mine'
                ? 'W Twoich kierunkach nie ma więcej ofert. Spróbuj „Zaskocz mnie”.'
                : 'Nie ma więcej świeżych ofert dla Twoich lotnisk, budżetu i terminu. Poszerz ustawienia w Profilu albo wróć po następnym imporcie.'}
            </p>
            <Button variant="outline" size="sm" onClick={() => (setLoading(true), loadMore(true))}>
              Sprawdź jeszcze raz
            </Button>
          </div>
        )}
        {toast && (
          <div className="pointer-events-none absolute inset-x-4 bottom-4 z-30 rounded-xl bg-foreground px-3 py-2 text-center text-sm font-medium text-background shadow-lg" role="status">
            {toast}
          </div>
        )}
      </div>
      {error && <p className="text-sm text-destructive">{error}</p>}

      <div className="flex items-center justify-center gap-4">
        <button
          type="button"
          onClick={() => undo.mutate()}
          disabled={undo.isPending || !meta?.swipes}
          className="flex size-11 items-center justify-center rounded-full border border-border bg-card text-amber-500 shadow-sm disabled:opacity-40"
          aria-label="Cofnij ostatnią kartę"
          title="Cofnij"
        >
          <RotateCcw className="size-5" />
        </button>
        <button
          type="button"
          onClick={() => deck.current?.swipe('left')}
          disabled={!cards.length}
          className="flex size-16 items-center justify-center rounded-full border border-border bg-card text-rose-500 shadow-md transition-transform hover:scale-105 disabled:opacity-40"
          aria-label="Nie (strzałka w lewo)"
          title="Nie (←)"
        >
          <X className="size-8" strokeWidth={3} />
        </button>
        <button
          type="button"
          onClick={() => deck.current?.swipe('up')}
          disabled={!cards.length}
          className="flex size-12 items-center justify-center rounded-full border border-border bg-card text-pink-500 shadow-md transition-transform hover:scale-105 disabled:opacity-40"
          aria-label="Bardzo! Obserwuj (strzałka w górę)"
          title="Bardzo! Dodaj do Obserwowanych (↑)"
        >
          <Heart className="size-6 fill-current" />
        </button>
        <button
          type="button"
          onClick={() => deck.current?.swipe('right')}
          disabled={!cards.length}
          className="flex size-16 items-center justify-center rounded-full border border-border bg-card text-emerald-600 shadow-md transition-transform hover:scale-105 disabled:opacity-40"
          aria-label="Tak (strzałka w prawo)"
          title="Tak (→)"
        >
          <Check className="size-8" strokeWidth={3} />
        </button>
      </div>
      <p className="hidden text-center text-[11px] text-muted-foreground sm:block">
        Przesuń w prawo = podoba mi się, w lewo = nie, w górę = bardzo (obserwuj). Na komputerze: strzałki ← → ↑.
      </p>
    </div>
  );
}

function LikedTab() {
  const qc = useQueryClient();
  const router = useRouter();
  const { prefs } = useUserPreferences();
  const liked = useQuery({ queryKey: ['discover', 'liked'], queryFn: fetchLiked });
  const remove = useMutation({ mutationFn: unlike, onSuccess: () => qc.invalidateQueries({ queryKey: ['discover'] }) });
  const available = (liked.data ?? []).filter((l) => l.offer?.is_available);
  const together = useMutation({
    mutationFn: () =>
      createPlan({
        title: 'Z polubionych',
        owner_name: prefs.display_name || undefined,
        offer_ids: available.slice(0, 6).map((l) => l.offer!.id),
      }),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ['together'] });
      router.push(`/wspolnie/${p.id}`);
    },
  });
  if (liked.isPending) return <div className="h-60 animate-pulse rounded-2xl bg-card" />;
  if (!liked.data?.length)
    return <p className="rounded-2xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">Przesuń kilka kart w prawo — polubione oferty pojawią się tutaj.</p>;
  return (
    <div className="flex flex-col gap-4">
      {available.length >= 2 && (
        <div className="flex flex-col gap-2 rounded-2xl border border-primary/30 bg-accent/60 p-4 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-sm">
            <span className="font-semibold">Nie możesz się zdecydować?</span> Wyślij {Math.min(6, available.length)} ostatnich polubionych żonie lub znajomym do głosowania.
          </p>
          <Button size="sm" onClick={() => together.mutate()} disabled={together.isPending}>
            <Users /> Wybierzmy razem
          </Button>
        </div>
      )}
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
        {liked.data.map((l) => (
          <div key={l.swipe_id} className="relative">
            {l.offer ? (
              <OfferListCard offer={l.offer} variant="grid" />
            ) : (
              <div className="rounded-2xl border border-border bg-card p-4 text-sm">
                {l.hotel_name} ({l.country}) — oferta zniknęła
              </div>
            )}
            <span className="absolute left-2.5 top-2.5 rounded-full bg-card/95 px-2 py-0.5 text-xs font-bold shadow-sm">{l.decision === 'love' ? '❤️ Bardzo' : '👍 Tak'}</span>
            {l.offer && !l.offer.is_available && (
              <span className="absolute inset-x-2.5 top-12 rounded-lg bg-black/70 px-2 py-1 text-center text-xs font-semibold text-white">Niedostępna u biura</span>
            )}
            <button
              type="button"
              onClick={() => remove.mutate(l.swipe_id)}
              className="absolute bottom-3 right-3 rounded-full bg-card px-2 py-1 text-[11px] font-semibold text-muted-foreground shadow-sm hover:text-destructive"
              title="Jednak nie (model też się tego nauczy)"
            >
              <ThumbsDown className="inline size-3" /> Jednak nie
            </button>
          </div>
        ))}
      </div>
    </div>
  );
}

function TasteTab() {
  const qc = useQueryClient();
  const taste = useQuery({ queryKey: ['discover', 'taste'], queryFn: fetchTaste });
  const [confirm, setConfirm] = useState(false);
  const reset = useMutation({ mutationFn: resetTaste, onSuccess: () => (qc.invalidateQueries({ queryKey: ['discover'] }), setConfirm(false)) });
  if (taste.isPending) return <div className="h-60 animate-pulse rounded-2xl bg-card" />;
  const t = taste.data;
  if (!t || t.swipes === 0)
    return <p className="rounded-2xl border border-dashed border-border p-8 text-center text-sm text-muted-foreground">Jeszcze nic nie wiem o Twoim guście. Oceń kilka kart.</p>;
  return (
    <div className="flex flex-col gap-4">
      <div className="grid grid-cols-3 gap-3">
        {[
          ['Ocenione', t.swipes],
          ['Na tak', t.likes],
          ['❤️ Bardzo', t.loves],
        ].map(([label, n]) => (
          <div key={label} className="rounded-2xl border border-border bg-card p-3 text-center">
            <div className="text-2xl font-bold tabular">{n}</div>
            <div className="text-xs text-muted-foreground">{label}</div>
          </div>
        ))}
      </div>
      <p className="text-sm text-muted-foreground">
        Tak wygląda Twój gust w liczbach. Na tej podstawie układam karty — ale zawsze z przewagą ofert tańszych niż zwykle, a co kilka kart pokazuję coś nowego.
      </p>
      <div className="grid gap-3 lg:grid-cols-2">
        {t.dimensions.map((d) => (
          <section key={d.dimension} className="flex flex-col gap-2 rounded-2xl border border-border bg-card p-4">
            <h3 className="text-sm font-bold">{d.title}</h3>
            <div className="flex flex-wrap gap-1.5">
              {d.liked.map((v) => (
                <span key={v.value} className="inline-flex items-center gap-1 rounded-full bg-emerald-100 px-2.5 py-1 text-xs font-semibold text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200">
                  <ThumbsUp className="size-3" /> {v.label} <span className="font-normal opacity-70">({v.likes}/{v.likes + v.nopes})</span>
                </span>
              ))}
              {d.disliked.map((v) => (
                <span key={v.value} className="inline-flex items-center gap-1 rounded-full bg-rose-100 px-2.5 py-1 text-xs font-semibold text-rose-900 dark:bg-rose-950 dark:text-rose-200">
                  <ThumbsDown className="size-3" /> {v.label} <span className="font-normal opacity-70">({v.nopes}×)</span>
                </span>
              ))}
            </div>
          </section>
        ))}
      </div>
      {confirm ? (
        <Button variant="destructive" size="sm" className="w-fit" onClick={() => reset.mutate()} disabled={reset.isPending}>
          Na pewno zapomnieć wszystkie oceny?
        </Button>
      ) : (
        <Button variant="ghost" size="sm" className="w-fit text-muted-foreground" onClick={() => setConfirm(true)}>
          Zacznij od nowa (zapomnij gust)
        </Button>
      )}
    </div>
  );
}

export function DiscoverScreen() {
  const [tab, setTab] = useState<Tab>('cards');
  // inny profil = inny gust i inne ustawienia: talia zaczyna się od nowa
  const { current } = useSearchProfiles();
  const liked = useQuery({ queryKey: ['discover', 'liked'], queryFn: fetchLiked });
  return (
    <div className="flex flex-col gap-3">
      <div className="flex gap-2 overflow-x-auto" role="tablist">
        {(
          [
            ['cards', 'Karty'],
            ['liked', `Polubione${liked.data?.length ? ` (${liked.data.length})` : ''}`],
            ['taste', 'Twój gust'],
          ] as [Tab, string][]
        ).map(([id, label]) => (
          <button
            key={id}
            type="button"
            role="tab"
            aria-selected={tab === id}
            onClick={() => setTab(id)}
            className={cn('h-8 flex-none rounded-full border px-3.5 text-[13px] font-medium', tab === id ? 'border-primary bg-primary text-primary-foreground' : 'border-input bg-card')}
          >
            {label}
          </button>
        ))}
      </div>
      {tab === 'cards' && <CardsTab key={current?.id ?? 'main'} />}
      {tab === 'liked' && <LikedTab />}
      {tab === 'taste' && <TasteTab />}
    </div>
  );
}
