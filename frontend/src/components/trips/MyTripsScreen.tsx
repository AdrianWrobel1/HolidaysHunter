'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';
import { AlertTriangle, Check, ExternalLink, Luggage, Plus, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import {
  fetchChecklists,
  fetchDocuments,
  saveDocuments,
  tickChecklist,
  type ChecklistItem,
  type TravelDocument,
  type TripChecklist,
} from '@/lib/trips';
import { cn } from '@/lib/utils';

const shortDate = (iso: string) => new Date(iso).toLocaleDateString('pl-PL', { day: 'numeric', month: 'short' });

const STATUS: Record<ChecklistItem['status'], { label: string; cls: string }> = {
  done: { label: 'zrobione', cls: 'text-muted-foreground' },
  overdue: { label: 'po terminie', cls: 'text-destructive font-semibold' },
  soon: { label: 'w tym tygodniu', cls: 'text-primary font-semibold' },
  later: { label: '', cls: 'text-muted-foreground' },
};

function ItemRow({ trip, item }: { trip: TripChecklist; item: ChecklistItem }) {
  const qc = useQueryClient();
  const tick = useMutation({
    mutationFn: (done: boolean) => tickChecklist(trip.offer_id, item.id, done),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['checklists'] });
      qc.invalidateQueries({ queryKey: ['today'] });
    },
  });
  const st = STATUS[item.status];
  const external = item.link?.startsWith('http');
  return (
    <li className={cn('flex gap-3 rounded-xl p-2.5', item.warning && 'bg-destructive/10')}>
      <button
        type="button"
        role="checkbox"
        aria-checked={item.done}
        aria-label={item.title}
        disabled={item.auto || tick.isPending}
        onClick={() => tick.mutate(!item.done)}
        className={cn(
          'mt-0.5 flex size-6 flex-none items-center justify-center rounded-md border',
          item.done ? 'border-primary bg-primary text-primary-foreground' : 'border-input bg-card hover:bg-secondary',
          item.auto && 'opacity-60',
        )}
      >
        {item.done && <Check className="size-4" aria-hidden="true" />}
      </button>
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <div className="flex flex-wrap items-baseline justify-between gap-x-3">
          <span className={cn('text-[15px] font-medium', item.done && 'text-muted-foreground line-through')}>
            {item.warning && <AlertTriangle className="mr-1 inline size-4 text-destructive" aria-hidden="true" />}
            {item.title}
          </span>
          <span className={cn('tabular text-xs', st.cls)}>
            {item.auto ? 'automatycznie' : `${st.label ? `${st.label} · ` : ''}do ${shortDate(item.due_date)}`}
          </span>
        </div>
        <p className="text-sm text-muted-foreground">{item.detail}</p>
        {item.link && (
          <Link
            href={item.link}
            target={external ? '_blank' : undefined}
            rel={external ? 'noopener noreferrer' : undefined}
            className="inline-flex items-center gap-1 text-sm font-medium text-primary underline-offset-2 hover:underline"
          >
            {item.link_label || 'Więcej'}
            {external && <ExternalLink className="size-3.5" aria-hidden="true" />}
          </Link>
        )}
      </div>
    </li>
  );
}

function TripCard({ trip }: { trip: TripChecklist }) {
  const groups = Array.from(new Set(trip.items.map((i) => i.group_label)));
  const pct = trip.total ? Math.round((trip.done / trip.total) * 100) : 0;
  return (
    <section id={trip.offer_id} className="flex scroll-mt-20 flex-col gap-3 rounded-2xl border border-border bg-card p-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="flex flex-col">
          <span className="text-2xl font-bold tracking-tight">{trip.countdown}</span>
          <Link href={`/oferta/${trip.offer_id}`} className="text-sm font-medium hover:underline">
            {trip.hotel_name} · {trip.country}
          </Link>
          <span className="text-xs text-muted-foreground">
            {trip.departure_date && shortDate(trip.departure_date)}
            {trip.return_date && ` – ${shortDate(trip.return_date)}`}
          </span>
        </div>
        <div className="flex min-w-40 flex-col items-end gap-1 text-xs text-muted-foreground">
          <span className="tabular">gotowe {trip.done} z {trip.total}</span>
          <span className="h-2 w-40 overflow-hidden rounded-full bg-secondary" aria-hidden="true">
            <span className="block h-full rounded-full bg-primary" style={{ width: `${pct}%` }} />
          </span>
        </div>
      </div>
      {groups.map((g) => (
        <div key={g} className="flex flex-col gap-1">
          <h3 className="px-1 text-xs font-semibold uppercase tracking-wide text-muted-foreground">{g}</h3>
          <ul className="flex flex-col gap-1">
            {trip.items
              .filter((i) => i.group_label === g)
              .map((i) => (
                <ItemRow key={i.id} trip={trip} item={i} />
              ))}
          </ul>
        </div>
      ))}
      <p className="text-xs text-muted-foreground">
        Zasady wjazdu sprawdzone: {trip.rules_checked}. Mogą się zmienić, więc przed wylotem zajrzyj na{' '}
        <a href={trip.msz_url} target="_blank" rel="noopener noreferrer" className="underline">
          stronę MSZ
        </a>
        . Przypomnienia o terminach przychodzą na Telegram.
      </p>
    </section>
  );
}

function Documents() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['travel-documents'], queryFn: fetchDocuments });
  // szkic edycji; null = pokazuj to, co zapisane na serwerze
  const [draft, setDocs] = useState<TravelDocument[] | null>(null);
  const docs = draft ?? q.data?.documents ?? [];
  const save = useMutation({
    mutationFn: () => saveDocuments(docs.filter((d) => d.person.trim() && d.expires_on)),
    onSuccess: (saved) => {
      qc.setQueryData(['travel-documents'], saved);
      setDocs(null);
      qc.invalidateQueries({ queryKey: ['checklists'] });
      qc.invalidateQueries({ queryKey: ['today'] });
    },
  });
  const set = (i: number, patch: Partial<TravelDocument>) => setDocs(docs.map((d, j) => (j === i ? { ...d, ...patch } : d)));
  return (
    <section id="dokumenty" className="flex scroll-mt-20 flex-col gap-3 rounded-2xl border border-border bg-card p-4">
      <div>
        <h2 className="text-[15px] font-semibold">Dokumenty podróżnych</h2>
        <p className="text-sm text-muted-foreground">
          Tylko kto, jaki dokument i do kiedy ważny (bez numerów). Lista sprawdzi, czy wystarczy na każdy kraj.
        </p>
      </div>
      <ul className="flex flex-col gap-2">
        {docs.map((d, i) => (
          <li key={i} className="flex flex-wrap items-center gap-2">
            <Input
              aria-label="Kto"
              placeholder="Imię"
              value={d.person}
              onChange={(e) => set(i, { person: e.target.value })}
              className="w-32"
              maxLength={40}
            />
            <select
              aria-label="Dokument"
              value={d.kind}
              onChange={(e) => set(i, { kind: e.target.value as TravelDocument['kind'] })}
              className="h-9 rounded-md border border-input bg-card px-2 text-sm"
            >
              <option value="passport">Paszport</option>
              <option value="id_card">Dowód osobisty</option>
            </select>
            <Input
              aria-label="Ważny do"
              type="date"
              value={d.expires_on}
              onChange={(e) => set(i, { expires_on: e.target.value })}
              className="w-40"
            />
            <Button variant="ghost" size="sm" aria-label="Usuń" onClick={() => setDocs(docs.filter((_, j) => j !== i))}>
              <Trash2 aria-hidden="true" />
            </Button>
          </li>
        ))}
      </ul>
      <div className="flex flex-wrap gap-2">
        <Button variant="outline" size="sm" onClick={() => setDocs([...docs, { person: '', kind: 'passport', expires_on: '' }])}>
          <Plus aria-hidden="true" />
          Dodaj dokument
        </Button>
        <Button size="sm" onClick={() => save.mutate()} disabled={save.isPending}>
          Zapisz
        </Button>
        {save.isSuccess && <span className="self-center text-xs text-muted-foreground">Zapisane</span>}
        {save.isError && <span className="self-center text-xs text-destructive">{(save.error as Error).message}</span>}
      </div>
    </section>
  );
}

export function MyTripsScreen() {
  const q = useQuery({ queryKey: ['checklists'], queryFn: fetchChecklists });
  return (
    <div className="flex flex-col gap-6 lg:grid lg:grid-cols-[minmax(0,2fr)_minmax(0,1fr)] lg:items-start lg:gap-8">
      <div className="flex flex-col gap-6">
        {q.isError && (
          <div role="alert" className="rounded-2xl border border-border bg-card p-5 text-sm">
            Nie udało się pobrać wyjazdów.
          </div>
        )}
        {q.data && q.data.length === 0 && (
          <div className="flex items-start gap-3 rounded-2xl border border-dashed border-input bg-card p-5 text-sm text-muted-foreground">
            <Luggage className="size-6 flex-none" aria-hidden="true" />
            <span>
              Nie masz jeszcze kupionego wyjazdu. Na stronie oferty kliknij <b>„Kupiłem”</b>: pojawi się tu odliczanie i lista rzeczy do
              załatwienia przed wylotem, a aplikacja będzie pilnować ceny.
            </span>
          </div>
        )}
        {q.data?.map((t) => <TripCard key={t.offer_id} trip={t} />)}
      </div>
      <Documents />
    </div>
  );
}
