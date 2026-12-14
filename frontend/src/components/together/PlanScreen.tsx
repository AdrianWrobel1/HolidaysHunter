'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import {
  AlertTriangle,
  Check,
  Copy,
  Link2,
  Lock,
  LockOpen,
  MessageCircle,
  Pencil,
  Plus,
  RefreshCw,
  Share2,
  Trash2,
  Trophy,
  X,
} from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet';
import { fetchWatchlist } from '@/lib/api';
import { fetchLiked } from '@/lib/discover';
import { formatDateRange, formatNights, formatPrice } from '@/lib/format';
import {
  addPlanItem,
  deletePlan,
  getPlan,
  ownerVote,
  removePlanItem,
  removeVoter,
  rotateLink,
  shareLink,
  updatePlan,
  updatePlanItem,
  type Plan,
  type PlanItem,
  type VoteValue,
} from '@/lib/together';
import { cn } from '@/lib/utils';
import type { OfferResponse } from '@/types/api';
import { FavouriteBanner, ItemFacts, ItemPrice, TallyChips, ValuePill, VoteButtons, VoteList } from './parts';

function useSetPlan(id: string) {
  const qc = useQueryClient();
  return (p: Plan) => {
    qc.setQueryData(['together', id], p);
    qc.invalidateQueries({ queryKey: ['together'], exact: true });
  };
}

function ChooseButton({ plan, itemId }: { plan: Plan; itemId: string }) {
  const setPlan = useSetPlan(plan.id);
  const choose = useMutation({ mutationFn: () => updatePlan(plan.id, { chosen_item_id: itemId, status: 'closed' }), onSuccess: setPlan });
  return (
    <Button size="sm" className="mt-2 w-fit" onClick={() => choose.mutate()} disabled={choose.isPending}>
      <Trophy /> Wybieramy to! (zamyka głosowanie)
    </Button>
  );
}

function ShareCard({ plan }: { plan: Plan }) {
  const { url, localOnly } = shareLink(plan);
  const [copied, setCopied] = useState(false);
  const n = plan.plan_items.length;
  const text = `Hej! Wybierzmy razem wakacje 🌴 „${plan.title}” – ${n} ${n === 1 ? 'oferta' : n < 5 ? 'oferty' : 'ofert'} do oceny. Kliknij i daj 👍, 👎 albo ❤️:`;
  const canShare = typeof navigator !== 'undefined' && 'share' in navigator;
  return (
    <section className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
      <div className="flex items-center gap-2">
        <Link2 className="size-4 text-primary" aria-hidden="true" />
        <h2 className="text-sm font-bold">Link dla żony, męża albo znajomych</h2>
      </div>
      <p className="text-xs text-muted-foreground">Bez logowania i bez instalowania. Każdy wpisuje imię i ocenia oferty kartami — jak w Tinderze.</p>
      <div className="flex gap-2">
        <Input readOnly value={url} onFocus={(e) => e.currentTarget.select()} className="font-mono text-xs" aria-label="Link do głosowania" />
        <Button
          variant="outline"
          className="h-11"
          onClick={async () => {
            await navigator.clipboard?.writeText(`${text} ${url}`).catch(() => undefined);
            setCopied(true);
            setTimeout(() => setCopied(false), 2000);
          }}
        >
          {copied ? <Check /> : <Copy />} {copied ? 'Skopiowano' : 'Kopiuj'}
        </Button>
      </div>
      <div className="flex flex-wrap gap-2">
        {canShare && (
          <Button size="sm" onClick={() => navigator.share({ title: plan.title, text, url }).catch(() => undefined)}>
            <Share2 /> Wyślij…
          </Button>
        )}
        <Button size="sm" variant="outline" asChild>
          <a href={`https://wa.me/?text=${encodeURIComponent(`${text} ${url}`)}`} target="_blank" rel="noopener noreferrer">
            <MessageCircle /> WhatsApp
          </a>
        </Button>
        <Button size="sm" variant="outline" asChild>
          <a href={`sms:?&body=${encodeURIComponent(`${text} ${url}`)}`}>SMS</a>
        </Button>
        <Button size="sm" variant="ghost" asChild>
          <a href={url} target="_blank" rel="noopener noreferrer">
            Podgląd jak gość
          </a>
        </Button>
      </div>
      {localOnly && (
        <p className="flex items-start gap-2 rounded-xl bg-orange-50 p-3 text-xs text-orange-900 dark:bg-orange-950/50 dark:text-orange-100">
          <AlertTriangle className="mt-0.5 size-4 flex-none" aria-hidden="true" />
          Ten adres działa tylko w Twojej sieci. Żeby link działał u innych, otwórz aplikację przez adres z telefonu (Tailscale, …ts.net) albo ustaw
          PUBLIC_APP_URL w backend/.env.
        </p>
      )}
    </section>
  );
}

function ItemRow({ plan, item, offer }: { plan: Plan; item: PlanItem; offer?: OfferResponse }) {
  const setPlan = useSetPlan(plan.id);
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState(item.note ?? '');
  const owner = plan.voter_list.find((v) => v.is_owner);
  const myVote = item.votes.find((v) => v.voter_id === owner?.id)?.value ?? null;
  const vote = useMutation({ mutationFn: (v: VoteValue | null) => ownerVote(plan.id, item.id, v), onSuccess: setPlan });
  const remove = useMutation({ mutationFn: () => removePlanItem(plan.id, item.id), onSuccess: setPlan });
  const saveNote = useMutation({ mutationFn: () => updatePlanItem(plan.id, item.id, note), onSuccess: (p) => (setPlan(p), setNoteOpen(false)) });
  const choose = useMutation({ mutationFn: () => updatePlan(plan.id, { chosen_item_id: item.id, status: 'closed' }), onSuccess: setPlan });
  const isFav = plan.favourite.item_id === item.id;
  const chosen = plan.chosen_item_id === item.id;
  const href = item.offer_id ? `/oferta/${item.offer_id}` : null;

  return (
    <li className={cn('flex flex-col gap-3 rounded-2xl border border-border bg-card p-3 lg:flex-row lg:gap-4', (isFav || chosen) && 'ring-2 ring-primary/50', !item.view.available && 'opacity-70')}>
      <div className="flex gap-3 lg:w-[46%] lg:flex-none">
        <div className="relative flex-none">
          <OfferImage src={item.view.image_url} alt={item.view.hotel_name} className="h-32 w-28 rounded-xl lg:h-36 lg:w-40" />
          <span className="absolute left-1.5 top-1.5 rounded-full bg-black/70 px-1.5 text-xs font-bold text-white">#{item.tally.rank}</span>
          {chosen && (
            <span className="absolute inset-x-1.5 bottom-1.5 flex items-center justify-center gap-1 rounded-full bg-emerald-600 px-1.5 text-[11px] font-bold text-white">
              <Trophy className="size-3" /> Wybrane
            </span>
          )}
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          {href ? (
            <Link href={href} className="hover:underline">
              <ItemFacts view={item.view} />
            </Link>
          ) : (
            <ItemFacts view={item.view} />
          )}
          <div className="flex flex-wrap items-end justify-between gap-2">
            <ValuePill pct={offer?.value?.pct ?? item.view.value_pct} />
            <ItemPrice view={item.view} />
          </div>
          {!item.view.available && <p className="text-xs font-semibold text-notice">Oferta zniknęła u biura — usuń ją albo dodaj podobną.</p>}
        </div>
      </div>
      <div className="flex min-w-0 flex-1 flex-col gap-2">
        <TallyChips item={item} />
        <VoteList votes={item.votes} missing={item.tally.missing} />
        {noteOpen ? (
          <div className="flex gap-2">
            <Input value={note} onChange={(e) => setNote(e.target.value)} maxLength={300} placeholder="Dlaczego ta? (zobaczą goście)" autoFocus />
            <Button size="sm" className="h-11" onClick={() => saveNote.mutate()} disabled={saveNote.isPending}>
              Zapisz
            </Button>
          </div>
        ) : item.note ? (
          <p className="text-xs text-foreground/80">💬 Twoja notka: {item.note}</p>
        ) : null}
        <div className="mt-auto flex flex-col gap-2 border-t border-border pt-2">
          <VoteButtons value={myVote} size="sm" disabled={vote.isPending || !plan.is_open} onVote={(v) => vote.mutate(v)} />
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
            <button type="button" className="inline-flex items-center gap-1 font-semibold text-muted-foreground hover:text-foreground" onClick={() => setNoteOpen((o) => !o)}>
              <Pencil className="size-3.5" /> {item.note ? 'Zmień notkę' : 'Notka dla gości'}
            </button>
            {!chosen && item.view.available && (
              <button type="button" className="inline-flex items-center gap-1 font-semibold text-primary hover:underline" onClick={() => choose.mutate()} disabled={choose.isPending}>
                <Trophy className="size-3.5" /> Wybieramy tę!
              </button>
            )}
            {item.view.offer_url && (
              <a href={item.view.offer_url} target="_blank" rel="noopener noreferrer" className="font-semibold text-primary hover:underline">
                Biuro ↗
              </a>
            )}
            <button type="button" className="ml-auto inline-flex items-center gap-1 font-semibold text-muted-foreground hover:text-destructive" onClick={() => remove.mutate()} disabled={remove.isPending}>
              <X className="size-3.5" /> Usuń z wyboru
            </button>
          </div>
        </div>
      </div>
    </li>
  );
}

function CandidateRow({ offer, inPlan, onAdd, busy, sub }: { offer: OfferResponse; inPlan: boolean; onAdd: () => void; busy: boolean; sub?: string }) {
  return (
    <li className="flex items-center gap-3 py-2">
      <OfferImage src={offer.image_url} alt={offer.hotel_name} className="h-14 w-16 flex-none rounded-lg" />
      <div className="min-w-0 flex-1">
        <p className="truncate text-sm font-semibold">{offer.hotel_name}</p>
        <p className="truncate text-xs text-muted-foreground">
          {offer.country} · {formatDateRange(offer.departure_date, offer.return_date)} · {formatNights(offer.duration_nights)} · {formatPrice(offer.price_per_person)}/os.
          {sub ? ` · ${sub}` : ''}
        </p>
      </div>
      <Button size="sm" variant={inPlan ? 'secondary' : 'outline'} disabled={inPlan || busy} onClick={onAdd}>
        {inPlan ? <Check /> : <Plus />} {inPlan ? 'Jest' : 'Dodaj'}
      </Button>
    </li>
  );
}

function AddCandidates({ plan, open, onOpenChange }: { plan: Plan; open: boolean; onOpenChange: (o: boolean) => void }) {
  const setPlan = useSetPlan(plan.id);
  const [tab, setTab] = useState<'watched' | 'liked'>('watched');
  const watch = useQuery({ queryKey: ['watchlist'], queryFn: fetchWatchlist, enabled: open });
  const liked = useQuery({ queryKey: ['discover', 'liked'], queryFn: fetchLiked, enabled: open });
  const add = useMutation({ mutationFn: (offerId: string) => addPlanItem(plan.id, offerId), onSuccess: setPlan });
  const inPlan = new Set(plan.offer_ids);
  const offers =
    tab === 'watched'
      ? (watch.data ?? []).map((w) => ({ offer: w.offer, sub: undefined }))
      : (liked.data ?? []).filter((l) => l.offer).map((l) => ({ offer: l.offer as OfferResponse, sub: l.decision === 'love' ? '❤️' : '👍' }));
  return (
    <Sheet open={open} onOpenChange={onOpenChange}>
      <SheetContent className="lg:max-w-2xl">
        <div className="flex flex-col gap-3 overflow-y-auto p-5">
          <SheetTitle>Dodaj oferty do wyboru</SheetTitle>
          <SheetDescription>Z Obserwowanych albo z polubionych w „Odkrywaj”. Inne dodasz przyciskiem „Wybierzmy razem” na stronie oferty.</SheetDescription>
          <div className="flex gap-2">
            {(['watched', 'liked'] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={cn('h-9 rounded-full border px-3 text-sm font-medium', tab === t ? 'border-foreground bg-foreground text-background' : 'border-input bg-card')}
              >
                {t === 'watched' ? 'Obserwowane' : 'Polubione'}
              </button>
            ))}
          </div>
          {add.error && <p className="text-sm text-destructive">{(add.error as Error).message}</p>}
          <ul className="divide-y divide-border">
            {offers.map(({ offer, sub }) => (
              <CandidateRow key={offer.id} offer={offer} sub={sub} inPlan={inPlan.has(offer.id)} busy={add.isPending} onAdd={() => add.mutate(offer.id)} />
            ))}
          </ul>
          {!offers.length && (
            <p className="py-6 text-center text-sm text-muted-foreground">
              {tab === 'watched' ? 'Nic nie obserwujesz.' : 'Nic jeszcze nie polubiłeś w „Odkrywaj”.'}{' '}
              <Link href={tab === 'watched' ? '/okazje' : '/odkrywaj'} className="font-semibold text-primary hover:underline">
                {tab === 'watched' ? 'Zobacz okazje' : 'Przesuwaj karty'}
              </Link>
            </p>
          )}
        </div>
      </SheetContent>
    </Sheet>
  );
}

function Settings({ plan }: { plan: Plan }) {
  const router = useRouter();
  const qc = useQueryClient();
  const setPlan = useSetPlan(plan.id);
  const [confirmDelete, setConfirmDelete] = useState(false);
  const [confirmRotate, setConfirmRotate] = useState(false);
  const toggle = useMutation({ mutationFn: () => updatePlan(plan.id, plan.is_open ? { status: 'closed' } : { status: 'open', clear_chosen: true }), onSuccess: setPlan });
  const rotate = useMutation({ mutationFn: () => rotateLink(plan.id), onSuccess: (p) => (setPlan(p), setConfirmRotate(false)) });
  const del = useMutation({
    mutationFn: () => deletePlan(plan.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['together'] });
      router.push('/wspolnie');
    },
  });
  const kick = useMutation({ mutationFn: (voterId: string) => removeVoter(plan.id, voterId), onSuccess: setPlan });
  return (
    <section className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
      <h2 className="text-sm font-bold">Kto głosuje</h2>
      <ul className="flex flex-col gap-1.5">
        {plan.voter_list.map((v) => (
          <li key={v.id} className="flex items-center justify-between gap-2 text-sm">
            <span>
              {v.name} {v.is_owner && <span className="text-xs text-muted-foreground">(Ty)</span>}
            </span>
            <span className="flex items-center gap-2 text-xs text-muted-foreground tabular">
              {v.voted}/{plan.plan_items.length}
              {!v.is_owner && (
                <button type="button" onClick={() => kick.mutate(v.id)} className="rounded p-1 hover:bg-secondary hover:text-destructive" aria-label={`Usuń ${v.name} i jego głosy`} title="Usuń tę osobę i jej głosy">
                  <X className="size-3.5" />
                </button>
              )}
            </span>
          </li>
        ))}
      </ul>
      <div className="flex flex-col gap-2 border-t border-border pt-3">
        <Button variant="outline" size="sm" onClick={() => toggle.mutate()} disabled={toggle.isPending}>
          {plan.is_open ? <Lock /> : <LockOpen />} {plan.is_open ? 'Zamknij głosowanie' : 'Otwórz głosowanie ponownie'}
        </Button>
        {confirmRotate ? (
          <Button variant="destructive" size="sm" onClick={() => rotate.mutate()} disabled={rotate.isPending}>
            Na pewno? Stary link przestanie działać
          </Button>
        ) : (
          <Button variant="outline" size="sm" onClick={() => setConfirmRotate(true)}>
            <RefreshCw /> Nowy link (stary wygaśnie)
          </Button>
        )}
        {confirmDelete ? (
          <Button variant="destructive" size="sm" onClick={() => del.mutate()} disabled={del.isPending}>
            Na pewno usunąć razem z głosami?
          </Button>
        ) : (
          <Button variant="ghost" size="sm" className="text-destructive" onClick={() => setConfirmDelete(true)}>
            <Trash2 /> Usuń ten wybór
          </Button>
        )}
      </div>
    </section>
  );
}

function TitleEditor({ plan }: { plan: Plan }) {
  const setPlan = useSetPlan(plan.id);
  const [editing, setEditing] = useState(false);
  const save = useMutation({
    mutationFn: (body: { title: string; note: string }) => updatePlan(plan.id, body),
    onSuccess: (p) => (setPlan(p), setEditing(false)),
  });
  if (!editing) {
    return (
      <div className="flex flex-col gap-1">
        <div className="flex items-center gap-2">
          <h1 className="text-2xl font-bold tracking-tight lg:text-3xl">{plan.title}</h1>
          <button type="button" onClick={() => setEditing(true)} className="rounded p-1.5 text-muted-foreground hover:bg-secondary" aria-label="Zmień nazwę i opis">
            <Pencil className="size-4" />
          </button>
          {!plan.is_open && <span className="rounded-full bg-secondary px-2 py-0.5 text-xs font-semibold">Zamknięte</span>}
        </div>
        {plan.note && <p className="text-sm text-muted-foreground">{plan.note}</p>}
      </div>
    );
  }
  return (
    <form
      className="flex w-full flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        const f = new FormData(e.currentTarget);
        save.mutate({ title: String(f.get('title') || ''), note: String(f.get('note') || '') });
      }}
    >
      <Input name="title" defaultValue={plan.title} maxLength={120} required aria-label="Nazwa" />
      <Input name="note" defaultValue={plan.note ?? ''} maxLength={1000} placeholder="Opis dla gości, np. „Lipiec, 2+1, do 12 tys.”" aria-label="Opis" />
      <div className="flex gap-2">
        <Button type="submit" size="sm" disabled={save.isPending}>
          Zapisz
        </Button>
        <Button type="button" variant="ghost" size="sm" onClick={() => setEditing(false)}>
          Anuluj
        </Button>
      </div>
    </form>
  );
}

export function PlanScreen({ id }: { id: string }) {
  const q = useQuery({ queryKey: ['together', id], queryFn: () => getPlan(id), refetchInterval: 20_000 });
  const [adding, setAdding] = useState(false);
  if (q.isPending) return <div className="h-96 animate-pulse rounded-2xl bg-card" />;
  if (q.error || !q.data) return <p className="text-sm text-destructive">{(q.error as Error)?.message ?? 'Nie udało się wczytać.'}</p>;
  const plan = q.data;
  const byId = Object.fromEntries(plan.plan_items.map((i) => [i.id, i]));
  const favItem = plan.favourite.item_id ? byId[plan.favourite.item_id] : undefined;
  const chosen = plan.chosen_item_id ? byId[plan.chosen_item_id] : undefined;

  return (
    <div className="flex flex-col gap-4">
      <Link href="/wspolnie" className="text-xs font-semibold text-muted-foreground hover:text-foreground">
        ← Wszystkie wspólne wybory
      </Link>
      <TitleEditor plan={plan} />
      <div className="grid gap-4 lg:grid-cols-[1fr_340px] lg:items-start">
        <div className="flex min-w-0 flex-col gap-4">
          <FavouriteBanner fav={plan.favourite} item={favItem} chosen={chosen}>
            {!chosen && favItem && plan.favourite.state === 'agreed' && <ChooseButton plan={plan} itemId={favItem.id} />}
          </FavouriteBanner>
          <div className="flex items-center justify-between gap-2">
            <h2 className="text-base font-bold">Kandydaci ({plan.plan_items.length})</h2>
            <Button size="sm" onClick={() => setAdding(true)}>
              <Plus /> Dodaj oferty
            </Button>
          </div>
          {plan.plan_items.length ? (
            <ol className="flex flex-col gap-3">
              {plan.plan_items.map((item) => (
                <ItemRow key={item.id} plan={plan} item={item} offer={plan.offers[item.id]} />
              ))}
            </ol>
          ) : (
            <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-border p-8 text-center">
              <p className="text-sm text-muted-foreground">Dodaj 2–6 ofert, między którymi się wahacie.</p>
              <Button size="sm" onClick={() => setAdding(true)}>
                <Plus /> Dodaj oferty
              </Button>
            </div>
          )}
        </div>
        <aside className="flex flex-col gap-4 lg:sticky lg:top-6">
          <ShareCard plan={plan} />
          <Settings plan={plan} />
        </aside>
      </div>
      <AddCandidates plan={plan} open={adding} onOpenChange={setAdding} />
    </div>
  );
}
