'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { ArrowUpRight, Check, ShieldCheck, Sparkles, Star } from 'lucide-react';

import { SectionCard } from '@/components/offer/OfferSections';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { cn } from '@/lib/utils';
import {
  addPurchase,
  deleteRiskNote,
  fetchDiy,
  fetchHotelCheck,
  fetchOfferRisk,
  fetchPurchases,
  planItinerary,
  removePurchase,
  saveHotelNote,
  saveRiskNote,
  zl,
  type HotelNote,
  type Itinerary,
  type Pace,
} from '@/lib/trips';
import { useUserPreferences } from '@/lib/value';
import type { OfferDetailResponse } from '@/types/api';
import { RiskList } from './RiskList';

const dm = (iso: string | null | undefined) => (iso ? new Date(iso).toLocaleDateString('pl-PL', { day: 'numeric', month: 'numeric' }) : '');

function Loading() {
  return <div className="h-16 animate-pulse rounded-xl bg-secondary" aria-label="Ładowanie" />;
}

// --- kupione -----------------------------------------------------------------------------------

/** „Kupiłem”: zapisuje zapłaconą cenę i od teraz pilnuje, czy ta sama wycieczka nie tanieje. */
export function PurchaseCard({ offer }: { offer: OfferDetailResponse }) {
  const qc = useQueryClient();
  const purchases = useQuery({ queryKey: ['purchases'], queryFn: fetchPurchases });
  const mine = purchases.data?.find((p) => p.offer_id === offer.id);
  const [open, setOpen] = useState(false);
  const [paid, setPaid] = useState(String(Math.round(Number(offer.price_per_person))));
  const [ref, setRef] = useState('');
  const save = useMutation({
    mutationFn: () => addPurchase({ offer_id: offer.id, paid_pp: Number(paid) || undefined, booking_ref: ref || undefined }),
    onSuccess: () => {
      setOpen(false);
      qc.invalidateQueries({ queryKey: ['purchases'] });
    },
  });
  const remove = useMutation({
    mutationFn: () => removePurchase(offer.id),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['purchases'] }),
  });

  if (mine) {
    return (
      <SectionCard title="Kupione: pilnuję ceny" aside={`od ${dm(mine.bought_at)}`}>
        <div className="flex items-start gap-3">
          <ShieldCheck className="mt-0.5 size-5 flex-none text-primary" aria-hidden="true" />
          <div className="flex flex-col gap-1 text-sm">
            <span>
              Zapłacone <b>{zl(mine.paid_pp)}</b>/os.
              {mine.best_now_pp !== null && (
                <>
                  {' '}· teraz najtaniej <b>{zl(mine.best_now_pp)}</b>/os.
                  {mine.elsewhere && mine.elsewhere.price_pp === mine.best_now_pp && ` (${mine.elsewhere.provider}, wylot ${mine.elsewhere.departure_city})`}
                </>
              )}
            </span>
            {mine.saving_total > 0 ? (
              <span className="font-semibold text-primary">Możesz odzyskać ok. {zl(mine.saving_total)}. Napiszę też na Telegramie przy kolejnych spadkach.</span>
            ) : (
              <span className="text-muted-foreground">Cena nie spadła poniżej zapłaconej. Jeśli spadnie, dostaniesz wiadomość na Telegramie.</span>
            )}
            {mine.saving_total > 0 && (
              <ul className="mt-1 list-disc pl-4 text-xs text-muted-foreground">
                {mine.tips.map((t) => (
                  <li key={t}>{t}</li>
                ))}
              </ul>
            )}
          </div>
        </div>
        <Button variant="ghost" size="sm" className="self-start" onClick={() => remove.mutate()} disabled={remove.isPending}>
          To nie jest kupione (usuń)
        </Button>
      </SectionCard>
    );
  }

  return (
    <SectionCard title="Kupiłeś tę wycieczkę?" aside="ochrona po zakupie">
      {!open ? (
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="text-sm text-muted-foreground">Zaznacz zakup, a aplikacja dalej pilnuje ceny. Gdy stanieje, wiesz, o ile upomnieć się w biurze.</p>
          <Button variant="outline" size="sm" onClick={() => setOpen(true)}>
            <Check aria-hidden="true" />
            Kupiłem
          </Button>
        </div>
      ) : (
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(e) => {
            e.preventDefault();
            save.mutate();
          }}
        >
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Zapłacone za osobę (zł)
            <Input inputMode="numeric" value={paid} onChange={(e) => setPaid(e.target.value.replace(/[^\d]/g, ''))} className="w-36" />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Nr rezerwacji (opcjonalnie)
            <Input value={ref} onChange={(e) => setRef(e.target.value)} className="w-44" maxLength={80} />
          </label>
          <Button type="submit" size="sm" disabled={save.isPending || !Number(paid)}>
            Zapisz
          </Button>
          {save.isError && <p className="w-full text-xs text-destructive">{(save.error as Error).message}</p>}
        </form>
      )}
    </SectionCard>
  );
}

// --- lot + hotel kontra pakiet -------------------------------------------------------------------

export function DiyCard({ offer }: { offer: OfferDetailResponse }) {
  const q = useQuery({ queryKey: ['diy', offer.id], queryFn: () => fetchDiy(offer.id), staleTime: 10 * 60_000 });
  const d = q.data;
  return (
    <SectionCard title="Pakiet czy lot + hotel osobno?" aside={d?.status === 'ok' ? 'realna cena lotu' : undefined}>
      {q.isPending ? (
        <Loading />
      ) : q.isError || !d ? (
        <p className="text-sm text-muted-foreground">Nie udało się porównać z lotem.</p>
      ) : d.status !== 'ok' ? (
        <p className="text-sm text-muted-foreground">{d.message}</p>
      ) : (
        <>
          <p className={cn('text-sm font-semibold', d.verdict === 'package' ? 'text-primary' : 'text-foreground')}>{d.verdict_text}</p>
          <dl className="tabular grid grid-cols-[1fr_auto] gap-x-3 gap-y-1 text-sm">
            <dt className="text-muted-foreground">Pakiet za {d.persons} os.</dt>
            <dd className="text-right font-medium">{zl(d.package_total)}</dd>
            <dt className="text-muted-foreground">
              Lot {d.fare!.origin}→{d.fare!.destination} {dm(d.fare!.depart_date)}–{dm(d.fare!.return_date)} ({zl(d.fare!.price_pp)}/os.)
            </dt>
            <dd className="text-right font-medium">− {zl(d.flight_total)}</dd>
            <dt className="text-muted-foreground">Bagaż i transfer (założenie)</dt>
            <dd className="text-right font-medium">− {zl(d.extras_total)}</dd>
            <dt className="font-semibold">Zostaje na hotel</dt>
            <dd className="text-right font-semibold">
              {zl(d.hotel_budget_total)} <span className="text-xs font-normal text-muted-foreground">({zl(d.hotel_budget_per_night)}/noc)</span>
            </dd>
          </dl>
          <div className="flex flex-wrap gap-2">
            <Button asChild variant="outline" size="sm">
              <a href={d.hotel_links.booking} target="_blank" rel="noopener noreferrer">
                Sprawdź hotel na Booking <ArrowUpRight aria-hidden="true" />
              </a>
            </Button>
            <Button asChild variant="outline" size="sm">
              <a href={d.hotel_links.google_hotels} target="_blank" rel="noopener noreferrer">
                Google Hotels <ArrowUpRight aria-hidden="true" />
              </a>
            </Button>
            {d.fare?.booking_url && (
              <Button asChild variant="outline" size="sm">
                <a href={d.fare.booking_url} target="_blank" rel="noopener noreferrer">
                  Lot w Aviasales <ArrowUpRight aria-hidden="true" />
                </a>
              </Button>
            )}
          </div>
          <ul className="flex flex-col gap-0.5 text-xs text-muted-foreground">
            {[...(d.notes || []), d.hotel_price_note].map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </>
      )}
    </SectionCard>
  );
}

// --- ryzyka ------------------------------------------------------------------------------------------

const MSZ_OPTIONS: [number, string][] = [
  [1, 'Zwykła ostrożność'],
  [2, 'Szczególna ostrożność'],
  [3, 'Odradza niekonieczne podróże'],
  [4, 'Odradza wszelkie podróże'],
];

export function RiskCard({ offer }: { offer: OfferDetailResponse }) {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['risk', offer.id], queryFn: () => fetchOfferRisk(offer.id), staleTime: 10 * 60_000 });
  const [editing, setEditing] = useState(false);
  const [level, setLevel] = useState(2);
  const [note, setNote] = useState('');
  const save = useMutation({
    mutationFn: () => saveRiskNote(offer.country, level, note),
    onSuccess: () => {
      setEditing(false);
      qc.invalidateQueries({ queryKey: ['risk'] });
    },
  });
  const clear = useMutation({
    mutationFn: () => deleteRiskNote(offer.country),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['risk'] }),
  });
  const r = q.data;
  return (
    <SectionCard title="Pogoda i bezpieczeństwo" aside="sezonowe ryzyka">
      {q.isPending || !r ? (
        <Loading />
      ) : (
        <>
          {r.items.length ? <RiskList items={r.items} /> : <p className="text-sm text-muted-foreground">W tym terminie nie znam typowych zagrożeń dla tego kierunku.</p>}
          <div className="rounded-xl bg-secondary px-3 py-2.5 text-sm">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <span className={cn('font-medium', (r.msz.level ?? 0) >= 3 && 'text-destructive')}>
                MSZ: {r.msz.label}
                {r.msz.checked_on && <span className="text-xs font-normal text-muted-foreground"> (sprawdzone {dm(r.msz.checked_on)}{r.msz.stale ? ', dawno' : ''})</span>}
              </span>
              <span className="flex gap-3 text-xs">
                <a href={r.msz.url} target="_blank" rel="noopener noreferrer" className="font-semibold text-primary hover:underline">
                  Komunikat MSZ
                </a>
                <a href={r.msz.odyseusz_url} target="_blank" rel="noopener noreferrer" className="font-semibold text-primary hover:underline">
                  Odyseusz
                </a>
              </span>
            </div>
            {r.msz.detail && <p className="mt-1 text-xs text-muted-foreground">{r.msz.detail}</p>}
            {!editing ? (
              <div className="mt-1.5 flex gap-3 text-xs">
                <button type="button" className="font-semibold text-primary hover:underline" onClick={() => setEditing(true)}>
                  {r.msz.level ? 'Zmień' : 'Zapisz, co mówi MSZ'} ({offer.country})
                </button>
                {r.msz.level && (
                  <button type="button" className="text-muted-foreground hover:underline" onClick={() => clear.mutate()}>
                    Usuń
                  </button>
                )}
              </div>
            ) : (
              <form
                className="mt-2 flex flex-col gap-2"
                onSubmit={(e) => {
                  e.preventDefault();
                  save.mutate();
                }}
              >
                <select value={level} onChange={(e) => setLevel(Number(e.target.value))} className="h-9 rounded-lg border border-input bg-card px-2 text-sm">
                  {MSZ_OPTIONS.map(([v, l]) => (
                    <option key={v} value={v}>
                      {l}
                    </option>
                  ))}
                </select>
                <Input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Np. dotyczy tylko północnego Synaju" maxLength={500} className="h-9" />
                <div className="flex gap-2">
                  <Button type="submit" size="sm" disabled={save.isPending}>
                    Zapisz
                  </Button>
                  <Button type="button" variant="ghost" size="sm" onClick={() => setEditing(false)}>
                    Anuluj
                  </Button>
                </div>
              </form>
            )}
          </div>
          <p className="text-xs text-muted-foreground">Ryzyka sezonowe to typowe zjawiska w tym czasie, a nie prognoza. Temperatura to średnia z wielu lat.</p>
        </>
      )}
    </SectionCard>
  );
}

// --- sprawdzenie hotelu -----------------------------------------------------------------------------

const GROUPS: [string, string][] = [
  ['opinie', 'Opinie'],
  ['zdjecia', 'Zdjęcia turystów'],
  ['plaza', 'Plaża i okolica'],
];

export function HotelCheckCard({ offer }: { offer: Pick<OfferDetailResponse, 'hotel_name' | 'country' | 'region' | 'city'> }) {
  const qc = useQueryClient();
  const key = ['hotel-check', offer.hotel_name, offer.country];
  const q = useQuery({ queryKey: key, queryFn: () => fetchHotelCheck({ name: offer.hotel_name, country: offer.country, region: offer.region, city: offer.city }) });
  const [edited, setEdited] = useState<HotelNote | null>(null);
  const draft: HotelNote | null =
    edited ?? (q.data ? q.data.note ?? { name: offer.hotel_name, country: offer.country, rating: null, note: '', tags: [], checked: {} } : null);
  const save = useMutation({
    mutationFn: (n: HotelNote) => saveHotelNote({ ...n, name: offer.hotel_name, country: offer.country }),
    onSuccess: () => qc.invalidateQueries({ queryKey: key }),
  });
  const update = (patch: Partial<HotelNote>, persist = true) => {
    if (!draft) return;
    const next = { ...draft, ...patch };
    setEdited(next);
    if (persist) save.mutate(next);
  };
  const done = draft ? GROUPS.filter(([g]) => draft.checked[g]).length : 0;

  return (
    <SectionCard title="Sprawdź hotel" aside={`${done}/3 sprawdzone`}>
      {q.isPending || !draft ? (
        <Loading />
      ) : (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            {GROUPS.map(([g, label]) => (
              <div key={g} className="flex flex-col gap-1.5">
                <label className="flex items-center gap-2 text-sm font-medium">
                  <input type="checkbox" className="size-4 accent-primary" checked={!!draft.checked[g]} onChange={(e) => update({ checked: { ...draft.checked, [g]: e.target.checked } })} />
                  {label}
                </label>
                {q.data!.links
                  .filter((l) => l.group === g)
                  .map((l) => (
                    <a key={l.key} href={l.url} target="_blank" rel="noopener noreferrer" className="flex items-center gap-1 text-xs font-semibold text-primary hover:underline">
                      {l.label} <ArrowUpRight className="size-3" aria-hidden="true" />
                    </a>
                  ))}
              </div>
            ))}
          </div>
          <div className="flex flex-col gap-2 border-t border-border pt-3">
            <div className="flex items-center gap-2">
              <span className="text-sm">Twoja ocena:</span>
              {[1, 2, 3, 4, 5].map((n) => (
                <button key={n} type="button" aria-label={`${n} na 5`} onClick={() => update({ rating: draft.rating === n ? null : n })}>
                  <Star className={cn('size-5', (draft.rating ?? 0) >= n ? 'fill-primary text-primary' : 'text-muted-foreground')} aria-hidden="true" />
                </button>
              ))}
            </div>
            <textarea
              value={draft.note}
              onChange={(e) => update({ note: e.target.value }, false)}
              onBlur={() => edited && save.mutate(edited)}
              placeholder="Twoje notatki: plaża, jedzenie, co piszą w opiniach…"
              maxLength={2000}
              rows={3}
              className="w-full rounded-lg border border-input bg-card px-3 py-2 text-sm outline-none focus-visible:border-ring"
            />
            <p className="text-xs text-muted-foreground">{save.isPending ? 'Zapisuję…' : 'Notatki i ocena są widoczne przy każdej ofercie tego hotelu.'}</p>
          </div>
        </>
      )}
    </SectionCard>
  );
}

// --- planer AI --------------------------------------------------------------------------------------

const PACES: [Pace, string][] = [
  ['relaks', 'Relaks'],
  ['zrownowazony', 'Pół na pół'],
  ['aktywny', 'Aktywnie'],
];

export function ItineraryCard({ offer }: { offer: OfferDetailResponse }) {
  const { prefs } = useUserPreferences();
  const [pace, setPace] = useState<Pace>('zrownowazony');
  const [plan, setPlan] = useState<Itinerary | null>(null);
  const [tab, setTab] = useState<'dni' | 'wycieczki' | 'pakowanie'>('dni');
  const run = useMutation({
    mutationFn: (refresh: boolean) => planItinerary(offer.id, { pace, child_ages: prefs.child_ages ?? [], refresh }),
    onSuccess: setPlan,
  });
  return (
    <SectionCard title="Plan wyjazdu" aside={plan ? (plan.source === 'gemini' ? 'ułożone przez AI (Gemini)' : 'ułożone regułami') : 'plan dnia, wycieczki, pakowanie'}>
      <div className="flex flex-wrap items-center gap-2">
        {PACES.map(([v, l]) => (
          <Button key={v} size="sm" variant={pace === v ? 'secondary' : 'ghost'} aria-pressed={pace === v} onClick={() => setPace(v)}>
            {l}
          </Button>
        ))}
        <Button size="sm" onClick={() => run.mutate(!!plan)} disabled={run.isPending} className="ml-auto">
          <Sparkles aria-hidden="true" />
          {run.isPending ? 'Układam…' : plan ? 'Ułóż od nowa' : 'Ułóż plan'}
        </Button>
      </div>
      {run.isError && <p className="text-sm text-destructive">{(run.error as Error).message}</p>}
      {plan && (
        <>
          {!plan.gemini_configured && (
            <p className="rounded-lg bg-secondary px-3 py-2 text-xs text-muted-foreground">
              Planer AI czeka na klucz Gemini (GEMINI_API_KEY w backend/.env). Do tego czasu plan układają proste reguły.
            </p>
          )}
          {plan.warning && <p className="text-xs text-notice">{plan.warning}</p>}
          <div className="flex gap-1 border-b border-border">
            {(['dni', 'wycieczki', 'pakowanie'] as const).map((t) => (
              <button
                key={t}
                type="button"
                onClick={() => setTab(t)}
                className={cn('-mb-px border-b-2 px-3 py-2 text-sm', tab === t ? 'border-primary font-semibold' : 'border-transparent text-muted-foreground')}
              >
                {t === 'dni' ? 'Dzień po dniu' : t === 'wycieczki' ? 'Wycieczki' : 'Pakowanie'}
              </button>
            ))}
          </div>
          {tab === 'dni' && (
            <ol className="flex flex-col gap-2.5">
              {plan.days.map((d) => (
                <li key={d.day} className="flex gap-3">
                  <span className="tabular w-12 flex-none text-xs text-muted-foreground">
                    Dzień {d.day}
                    <br />
                    {dm(d.date)}
                  </span>
                  <div className="min-w-0 text-sm">
                    <div className="font-medium">{d.title}</div>
                    <ul className="text-xs leading-relaxed text-muted-foreground">
                      {d.plan.map((p) => (
                        <li key={p}>• {p}</li>
                      ))}
                    </ul>
                  </div>
                </li>
              ))}
            </ol>
          )}
          {tab === 'wycieczki' &&
            (plan.excursions.length ? (
              <ul className="flex flex-col gap-2">
                {plan.excursions.map((e) => (
                  <li key={e.name} className="text-sm">
                    <div className="font-medium">{e.name}</div>
                    <div className="text-xs text-muted-foreground">
                      {e.why}
                      {e.tip ? ` · ${e.tip}` : ''}
                    </div>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="text-sm text-muted-foreground">Nie znam popularnych wycieczek dla tego miejsca. Z kluczem Gemini plan je zaproponuje.</p>
            ))}
          {tab === 'pakowanie' && (
            <div className="grid gap-3 sm:grid-cols-2">
              {plan.packing.map((g) => (
                <div key={g.category}>
                  <div className="text-sm font-medium">{g.category}</div>
                  <ul className="text-xs leading-relaxed text-muted-foreground">
                    {g.items.map((i) => (
                      <li key={i}>☐ {i}</li>
                    ))}
                  </ul>
                </div>
              ))}
            </div>
          )}
          {plan.tips.length > 0 && (
            <ul className="flex flex-col gap-1 border-t border-border pt-2 text-xs text-muted-foreground">
              {plan.tips.map((t) => (
                <li key={t}>💡 {t}</li>
              ))}
            </ul>
          )}
          <p className="text-xs text-muted-foreground">{plan.note}</p>
        </>
      )}
    </SectionCard>
  );
}

/** Wszystkie sekcje wyjazdowe na stronie oferty, w jednym miejscu. */
export function OfferTripSections({ offer }: { offer: OfferDetailResponse }) {
  return (
    <>
      <PurchaseCard offer={offer} />
      <div className="grid gap-4 lg:gap-5 xl:grid-cols-2">
        <DiyCard offer={offer} />
        <RiskCard offer={offer} />
      </div>
      <HotelCheckCard offer={offer} />
      <ItineraryCard offer={offer} />
    </>
  );
}
