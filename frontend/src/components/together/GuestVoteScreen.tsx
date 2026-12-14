'use client';

import { useQuery, useQueryClient } from '@tanstack/react-query';
import { useMemo, useRef, useState } from 'react';
import { Check, MessageCircle, Pencil, RotateCcw } from 'lucide-react';

import { Logo } from '@/components/app/Logo';
import { ThemeToggle } from '@/components/app/ThemeToggle';
import { SwipeDeck, type SwipeDeckHandle, type SwipeDir } from '@/components/discover/SwipeDeck';
import { OfferImage } from '@/components/offers/OfferImage';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  getPublicPlan,
  guestVote,
  joinPlan,
  renameMe,
  voterKey,
  type PlanItem,
  type PublicPlan,
  type VoteValue,
} from '@/lib/together';
import { cn } from '@/lib/utils';
import { AgencyLink, FavouriteBanner, ItemFacts, ItemPrice, TallyChips, ValuePill, VoteButtons, VoteList } from './parts';

const DIR_VOTE: Record<SwipeDir, VoteValue> = { left: -1, right: 1, up: 2 };

function GuestCard({ item, onComment }: { item: PlanItem; onComment: () => void }) {
  const v = item.view;
  return (
    <article className="flex h-full flex-col overflow-hidden rounded-3xl border border-border bg-card shadow-lg">
      <div className="relative h-[58%] min-h-40 flex-none">
        <OfferImage src={v.image_url} alt={v.hotel_name} className="pointer-events-none size-full" />
        <ValuePill pct={v.value_pct} className="absolute left-3 top-3" />
        {!v.available && (
          <span className="absolute inset-x-3 bottom-3 rounded-lg bg-black/70 px-2 py-1 text-center text-xs font-semibold text-white">
            Ta oferta właśnie zniknęła u biura
          </span>
        )}
      </div>
      <div className="flex flex-1 flex-col gap-2 overflow-y-auto p-4">
        <div className="flex items-start justify-between gap-3">
          <ItemFacts view={v} />
          <ItemPrice view={v} className="flex-none" />
        </div>
        {item.note && <p className="rounded-xl bg-accent px-3 py-2 text-sm text-accent-foreground">💬 {item.note}</p>}
        <div className="mt-auto flex items-center justify-between gap-2 pt-1">
          <AgencyLink view={v} />
          <button type="button" onClick={onComment} className="inline-flex items-center gap-1 text-xs font-semibold text-muted-foreground hover:text-foreground">
            <MessageCircle className="size-3.5" aria-hidden="true" /> Dodaj komentarz
          </button>
        </div>
      </div>
    </article>
  );
}

function Intro({ plan, onJoin }: { plan: PublicPlan; onJoin: (name: string) => Promise<void> }) {
  const [name, setName] = useState('');
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const imgs = plan.items.map((i) => i.view.image_url).filter(Boolean).slice(0, 4) as string[];
  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-4 gap-1.5 overflow-hidden rounded-2xl">
        {imgs.map((src, i) => (
          <OfferImage key={i} src={src} alt="" className="aspect-square w-full" />
        ))}
      </div>
      <div className="flex flex-col gap-2">
        <p className="text-sm font-semibold text-primary">{plan.owner_name} zaprasza Cię do wspólnego wyboru 🌴</p>
        <h1 className="text-2xl font-bold tracking-tight">{plan.title}</h1>
        {plan.note && <p className="text-sm text-foreground/80">{plan.note}</p>}
        <p className="text-sm text-muted-foreground">
          {plan.items.length} {plan.items.length === 1 ? 'oferta' : plan.items.length < 5 ? 'oferty' : 'ofert'} do oceny. Przesuń kartę w prawo (tak),
          w lewo (nie) albo w górę (bardzo chcę) — albo użyj przycisków. Na końcu zobaczysz wspólnego faworyta.
        </p>
      </div>
      {plan.is_open ? (
        <form
          className="flex flex-col gap-2"
          onSubmit={async (e) => {
            e.preventDefault();
            setBusy(true);
            setError(null);
            try {
              await onJoin(name);
            } catch (err) {
              setError((err as Error).message);
            } finally {
              setBusy(false);
            }
          }}
        >
          <label className="text-sm font-medium" htmlFor="guest-name">
            Jak masz na imię?
          </label>
          <div className="flex gap-2">
            <Input id="guest-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="np. Ania" maxLength={40} autoFocus required />
            <Button type="submit" disabled={busy || !name.trim()}>
              Zaczynamy
            </Button>
          </div>
          {error && <p className="text-sm text-destructive">{error}</p>}
          <p className="text-xs text-muted-foreground">Nie trzeba się logować. Imię widzą tylko osoby z tym linkiem.</p>
        </form>
      ) : (
        <p className="rounded-xl bg-secondary p-3 text-sm">Głosowanie jest już zamknięte. Poniżej wynik.</p>
      )}
    </div>
  );
}

function CommentBox({ initial, onSave, onClose }: { initial: string; onSave: (c: string) => void; onClose: () => void }) {
  const [text, setText] = useState(initial);
  return (
    <div className="flex flex-col gap-2 rounded-2xl border border-border bg-card p-3">
      <textarea
        value={text}
        onChange={(e) => setText(e.target.value)}
        maxLength={300}
        rows={2}
        autoFocus
        placeholder="np. Super basen, ale daleko od plaży"
        className="w-full resize-none rounded-lg border border-input bg-background px-3 py-2 text-sm outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
      />
      <div className="flex justify-end gap-2">
        <Button variant="ghost" size="sm" onClick={onClose}>
          Anuluj
        </Button>
        <Button size="sm" onClick={() => onSave(text)}>
          Zapisz komentarz
        </Button>
      </div>
    </div>
  );
}

export function GuestVoteScreen({ token }: { token: string }) {
  const qc = useQueryClient();
  const query = useQuery({
    queryKey: ['public-plan', token],
    queryFn: () => getPublicPlan(token),
    refetchInterval: 20_000,
    retry: false,
  });
  const plan = query.data ?? null;
  const setPlan = (p: PublicPlan) => qc.setQueryData(['public-plan', token], p);
  const load = () => query.refetch();
  const [actionError, setError] = useState<string | null>(null);
  const error = actionError ?? (query.error ? (query.error as Error).message : null);
  const [mode, setMode] = useState<'deck' | 'results'>('deck');
  const [comments, setComments] = useState<Record<string, string>>({});
  const [commentFor, setCommentFor] = useState<string | null>(null);
  const [renaming, setRenaming] = useState(false);
  const [saving, setSaving] = useState(false);
  const deck = useRef<SwipeDeckHandle>(null);

  const myVotes = useMemo(() => plan?.me?.votes ?? {}, [plan]);
  // kolejność od właściciela (nie ranking), żeby cudze głosy nie sugerowały wyboru
  const ordered = useMemo(() => [...(plan?.items ?? [])].sort((a, b) => a.position - b.position), [plan]);
  const toVote = ordered.filter((i) => !(i.id in myVotes));
  const joined = Boolean(plan?.me) && Boolean(voterKey(token));
  const showResults = plan && (!plan.is_open || mode === 'results' || (joined && toVote.length === 0));

  const vote = async (item: PlanItem, value: VoteValue | null) => {
    setSaving(true);
    try {
      setPlan(await guestVote(token, item.id, value, comments[item.id] ?? myVotes[item.id]?.comment ?? null));
    } catch (e) {
      setError((e as Error).message);
      load();
    } finally {
      setSaving(false);
    }
  };

  if (error && !plan) {
    return (
      <Shell>
        <div className="flex flex-col gap-2 rounded-2xl border border-border bg-card p-5">
          <h1 className="text-lg font-bold">Nie da się otworzyć tego linku</h1>
          <p className="text-sm text-muted-foreground">{error} Poproś osobę, która go wysłała, o nowy link.</p>
        </div>
      </Shell>
    );
  }
  if (!plan) {
    return (
      <Shell>
        <div className="h-[520px] animate-pulse rounded-3xl bg-card" aria-label="Wczytywanie" />
      </Shell>
    );
  }

  if (!joined && plan.is_open) {
    return (
      <Shell>
        <Intro
          plan={plan}
          onJoin={async (name) => {
            await joinPlan(token, name);
            await load();
            setMode('deck');
          }}
        />
      </Shell>
    );
  }

  if (!showResults) {
    const current = toVote[0];
    const done = ordered.length - toVote.length;
    return (
      <Shell>
        <div className="flex flex-col gap-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-xs text-muted-foreground">
                {plan.me?.name}, oceń oferty · zaprasza {plan.owner_name}
              </p>
              <h1 className="text-lg font-bold leading-tight">{plan.title}</h1>
            </div>
            <span className="rounded-full bg-secondary px-2.5 py-1 text-xs font-semibold tabular">
              {done + 1} / {ordered.length}
            </span>
          </div>
          <div className="h-1.5 overflow-hidden rounded-full bg-secondary">
            <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${(done / Math.max(1, ordered.length)) * 100}%` }} />
          </div>
          <SwipeDeck
            ref={deck}
            items={toVote}
            getKey={(i) => i.id}
            className="h-[clamp(380px,calc(100dvh_-_260px),600px)]"
            labels={{ left: 'NIE', right: 'TAK', up: '❤️ BARDZO' }}
            keyboard={!commentFor}
            renderCard={(item) => <GuestCard item={item} onComment={() => setCommentFor(item.id)} />}
            onSwipe={(item, dir) => vote(item, DIR_VOTE[dir])}
          />
          {commentFor && current && commentFor === current.id ? (
            <CommentBox
              initial={comments[current.id] ?? ''}
              onClose={() => setCommentFor(null)}
              onSave={(c) => {
                setComments((p) => ({ ...p, [current.id]: c }));
                setCommentFor(null);
              }}
            />
          ) : (
            comments[current?.id ?? ''] && <p className="text-xs text-muted-foreground">Twój komentarz: „{comments[current!.id]}” (zapisze się z głosem)</p>
          )}
          <VoteButtons value={null} disabled={saving || !current} size="lg" onVote={(v) => v && deck.current?.swipe(v === -1 ? 'left' : v === 1 ? 'right' : 'up')} />
          {done > 0 && (
            <button type="button" onClick={() => setMode('results')} className="text-center text-xs font-semibold text-muted-foreground hover:text-foreground">
              Pokaż, jak głosowali inni →
            </button>
          )}
        </div>
      </Shell>
    );
  }

  const byId = Object.fromEntries(plan.items.map((i) => [i.id, i]));
  const favItem = plan.favourite.item_id ? byId[plan.favourite.item_id] : undefined;
  const chosen = plan.chosen_item_id ? byId[plan.chosen_item_id] : undefined;
  return (
    <Shell>
      <div className="flex flex-col gap-4">
        <div className="flex flex-wrap items-end justify-between gap-2">
          <div>
            <p className="text-xs text-muted-foreground">Wspólny wybór · zaprasza {plan.owner_name}</p>
            <h1 className="text-2xl font-bold tracking-tight">{plan.title}</h1>
          </div>
          {plan.me && (
            <div className="flex items-center gap-2 text-xs text-muted-foreground">
              Głosujesz jako <span className="font-semibold text-foreground">{plan.me.name}</span>
              <button type="button" onClick={() => setRenaming((r) => !r)} className="rounded p-1 hover:bg-secondary" aria-label="Zmień imię">
                <Pencil className="size-3.5" />
              </button>
            </div>
          )}
        </div>
        {renaming && plan.me && (
          <form
            className="flex gap-2"
            onSubmit={async (e) => {
              e.preventDefault();
              const name = new FormData(e.currentTarget).get('name') as string;
              try {
                await renameMe(token, name);
                setRenaming(false);
                load();
              } catch (err) {
                setError((err as Error).message);
              }
            }}
          >
            <Input name="name" defaultValue={plan.me.name} maxLength={40} required />
            <Button type="submit" size="sm" className="h-11">
              <Check /> Zapisz
            </Button>
          </form>
        )}
        <FavouriteBanner fav={plan.favourite} item={favItem} chosen={chosen} />
        {plan.voters.length > 0 && <p className="text-xs text-muted-foreground">Głosowali: {plan.voters.join(', ')}</p>}
        {!plan.is_open && !chosen && <p className="rounded-xl bg-secondary p-3 text-sm">Głosowanie jest zamknięte.</p>}
        {plan.is_open && toVote.length > 0 && joined && (
          <Button variant="outline" onClick={() => setMode('deck')}>
            <RotateCcw /> Oceń pozostałe ({toVote.length})
          </Button>
        )}
        <ol className="flex flex-col gap-3">
          {plan.items.map((item) => {
            const mine = myVotes[item.id];
            const visible = !plan.is_open || Boolean(mine);
            return (
              <li key={item.id} className={cn('flex flex-col gap-3 rounded-2xl border border-border bg-card p-3', item.id === favItem?.id && 'ring-2 ring-primary/50')}>
                <div className="flex gap-3">
                  <div className="relative flex-none">
                    <OfferImage src={item.view.image_url} alt={item.view.hotel_name} className="h-28 w-24 rounded-xl sm:w-36" />
                    <span className="absolute left-1.5 top-1.5 rounded-full bg-black/70 px-1.5 text-xs font-bold text-white">#{item.tally.rank}</span>
                  </div>
                  <div className="flex min-w-0 flex-1 flex-col gap-1">
                    <ItemFacts view={item.view} />
                    <div className="flex flex-wrap items-end justify-between gap-2">
                      <ValuePill pct={item.view.value_pct} />
                      <ItemPrice view={item.view} />
                    </div>
                  </div>
                </div>
                {item.note && <p className="text-xs text-foreground/80">💬 {plan.owner_name}: {item.note}</p>}
                {visible ? (
                  <>
                    <TallyChips item={item} />
                    <VoteList votes={item.votes} missing={item.tally.missing} />
                  </>
                ) : (
                  <p className="text-xs text-muted-foreground">Zagłosuj, żeby zobaczyć głosy innych.</p>
                )}
                {plan.is_open && joined && (
                  <div className="flex flex-col gap-1.5 border-t border-border pt-3">
                    <p className="text-xs font-medium text-muted-foreground">Twój głos</p>
                    <VoteButtons value={mine?.value} size="sm" disabled={saving} onVote={(v) => vote(item, v)} />
                  </div>
                )}
                <AgencyLink view={item.view} />
              </li>
            );
          })}
        </ol>
      </div>
    </Shell>
  );
}

function Shell({ children }: { children: React.ReactNode }) {
  return (
    <main className="mx-auto flex min-h-dvh w-full max-w-xl flex-col gap-4 px-4 pb-10 pt-4">
      <header className="flex items-center justify-between">
        <span className="flex items-center gap-2 text-sm font-bold">
          <Logo /> HolidaysHunter
        </span>
        <ThemeToggle compact />
      </header>
      {children}
    </main>
  );
}
