'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useState } from 'react';
import { Bell, Eye, Plus, Trash2, X } from 'lucide-react';

import { FlightCard } from './FlightCard';
import { AirportChips, PlacePicker, Toggle } from './controls';

import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import {
  type FlightWatch,
  type FlightWatchInput,
  createWatch,
  deleteWatch,
  fetchWatches,
  flightDate,
  previewWatch,
  updateWatch,
  zl,
} from '@/lib/flights';

export interface WatchDraft {
  origins: string[];
  destinations: string[];
  destination_names: string[];
  one_way: boolean;
  max_price: number | null;
  min_days: number | null;
  max_days: number | null;
}

const toInput = (w: FlightWatch): FlightWatchInput => ({
  name: w.name,
  origins: w.origins,
  destinations: w.destinations,
  date_from: w.date_from,
  date_to: w.date_to,
  one_way: w.one_way,
  min_days: w.min_days,
  max_days: w.max_days,
  max_price: w.max_price,
  min_discount_pct: w.min_discount_pct,
  direct_only: w.direct_only,
  avoid_night: w.avoid_night,
  is_active: w.is_active,
});

/** Alerty lotnicze: Telegram, gdy pojawi się lot spełniający warunki. */
export function WatchesTab({ draft, onDraftUsed }: { draft: WatchDraft | null; onDraftUsed: () => void }) {
  const qc = useQueryClient();
  const watches = useQuery({ queryKey: ['flight-watches'], queryFn: fetchWatches });
  const [manualOpen, setFormOpen] = useState(false);
  const formOpen = manualOpen || draft !== null;

  const invalidate = () => qc.invalidateQueries({ queryKey: ['flight-watches'] });
  const toggle = useMutation({ mutationFn: (w: FlightWatch) => updateWatch(w.id, { ...toInput(w), is_active: !w.is_active }), onSuccess: invalidate });
  const remove = useMutation({ mutationFn: (id: string) => deleteWatch(id), onSuccess: invalidate });
  const [preview, setPreview] = useState<string | null>(null);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="max-w-2xl text-sm text-muted-foreground">
          Alert wysyła wiadomość na Telegram, gdy pojawi się lot spełniający warunki. Przed wysłaniem cena jest sprawdzana ponownie. Ten sam lot dostaniesz drugi raz tylko, gdy
          stanieje o co najmniej 5% i 30 zł.
        </p>
        {!formOpen && (
          <Button onClick={() => setFormOpen(true)}>
            <Plus aria-hidden="true" />
            Nowy alert
          </Button>
        )}
      </div>

      {formOpen && (
        <WatchForm
          key={draft ? draft.destinations.join(',') + draft.origins.join(',') : 'new'}
          draft={draft}
          onClose={() => {
            setFormOpen(false);
            onDraftUsed();
          }}
          onSaved={() => {
            setFormOpen(false);
            onDraftUsed();
            invalidate();
          }}
        />
      )}

      {watches.data?.length === 0 && !formOpen && (
        <div className="rounded-2xl border border-dashed border-border p-6 text-sm text-muted-foreground">
          Nie masz jeszcze alertów lotniczych. Najprościej: w „Dokądkolwiek” albo „Okazje” kliknij „Alert” przy locie, który Cię interesuje.
        </div>
      )}

      <div className="grid gap-3 lg:grid-cols-2">
        {watches.data?.map((w) => (
          <div key={w.id} className="flex flex-col gap-2 rounded-2xl border border-border bg-card p-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <h3 className="flex items-center gap-1.5 font-bold">
                  <Bell className="size-4 text-primary" aria-hidden="true" />
                  <span className="truncate">{w.name}</span>
                </h3>
                <p className="text-sm text-muted-foreground">{describe(w)}</p>
              </div>
              <Switch checked={w.is_active} onCheckedChange={() => toggle.mutate(w)} aria-label={w.is_active ? 'Wyłącz alert' : 'Włącz alert'} />
            </div>
            <div className="flex gap-2">
              <Button size="sm" variant="outline" onClick={() => setPreview(preview === w.id ? null : w.id)}>
                <Eye aria-hidden="true" />
                Co pasuje teraz
              </Button>
              <Button size="sm" variant="ghost" className="text-destructive" onClick={() => remove.mutate(w.id)}>
                <Trash2 aria-hidden="true" />
                Usuń
              </Button>
            </div>
            {preview === w.id && <Preview id={w.id} />}
          </div>
        ))}
      </div>
    </div>
  );
}

function describe(w: FlightWatch): string {
  const parts = [
    `z ${w.origin_names.map((n) => n.split(' (')[0]).join(', ')}`,
    w.destinations.length ? `do ${w.destination_names.join(', ')}` : 'dokądkolwiek',
    w.one_way ? 'w jedną stronę' : w.min_days || w.max_days ? `${w.min_days ?? 1}–${w.max_days ?? '∞'} dni` : 'tam i z powrotem',
    w.date_from || w.date_to ? `${w.date_from ? flightDate(w.date_from) : 'od teraz'} – ${w.date_to ? flightDate(w.date_to) : 'bez końca'}` : '',
    w.max_price ? `do ${zl(w.max_price)}` : '',
    w.min_discount_pct ? `min. ${w.min_discount_pct}% taniej niż zwykle` : '',
    w.direct_only ? 'bez przesiadek' : '',
    w.avoid_night ? 'bez nocnych lotów' : '',
  ];
  return parts.filter(Boolean).join(' · ');
}

function Preview({ id }: { id: string }) {
  const q = useQuery({ queryKey: ['flight-watch-preview', id], queryFn: () => previewWatch(id) });
  if (q.isLoading) return <p className="text-sm text-muted-foreground">Sprawdzam…</p>;
  if (q.isError) return <p className="text-sm text-destructive">{(q.error as Error).message}</p>;
  if (!q.data?.length) return <p className="text-sm text-muted-foreground">Teraz nic nie pasuje. Alert przyjdzie, gdy coś się pojawi.</p>;
  return (
    <div className="flex flex-col gap-2">
      {q.data.slice(0, 5).map((f) => (
        <FlightCard key={f.key} fare={f} />
      ))}
    </div>
  );
}

function WatchForm({ draft, onClose, onSaved }: { draft: WatchDraft | null; onClose: () => void; onSaved: () => void }) {
  const [origins, setOrigins] = useState<string[]>(draft?.origins ?? ['WAW']);
  const [dests, setDests] = useState<{ code: string; name: string }[]>(
    draft ? draft.destinations.map((c, i) => ({ code: c, name: draft.destination_names[i] ?? c })) : [],
  );
  const [oneWay, setOneWay] = useState(draft?.one_way ?? false);
  const [minDays, setMinDays] = useState(draft?.min_days ? String(draft.min_days) : '');
  const [maxDays, setMaxDays] = useState(draft?.max_days ? String(draft.max_days) : '');
  const [dateFrom, setDateFrom] = useState('');
  const [dateTo, setDateTo] = useState('');
  const [maxPrice, setMaxPrice] = useState(draft?.max_price ? String(draft.max_price) : '');
  const [minDiscount, setMinDiscount] = useState(draft ? '' : '25');
  const [direct, setDirect] = useState(false);
  const [noNight, setNoNight] = useState(true);
  const [name, setName] = useState('');

  const save = useMutation({
    mutationFn: () =>
      createWatch({
        name,
        origins,
        destinations: dests.map((d) => d.code),
        one_way: oneWay,
        min_days: oneWay ? null : Number(minDays) || null,
        max_days: oneWay ? null : Number(maxDays) || null,
        date_from: dateFrom || null,
        date_to: dateTo || null,
        max_price: Number(maxPrice) || null,
        min_discount_pct: Number(minDiscount) || null,
        direct_only: direct,
        avoid_night: noNight,
        is_active: true,
      }),
    onSuccess: onSaved,
  });

  const num = (set: (v: string) => void) => (e: React.ChangeEvent<HTMLInputElement>) => set(e.target.value.replace(/\D/g, ''));

  return (
    <form
      className="flex flex-col gap-4 rounded-2xl border border-primary/40 bg-card p-4"
      onSubmit={(e) => {
        e.preventDefault();
        save.mutate();
      }}
    >
      <div className="flex items-center justify-between">
        <h2 className="text-lg font-bold">Nowy alert lotniczy</h2>
        <Button type="button" size="icon" variant="ghost" aria-label="Zamknij" onClick={onClose}>
          <X />
        </Button>
      </div>
      <div>
        <p className="mb-1.5 text-sm font-semibold">Skąd</p>
        <AirportChips value={origins} onChange={setOrigins} />
      </div>
      <div>
        <p className="mb-1.5 text-sm font-semibold">Dokąd (puste = dokądkolwiek)</p>
        <div className="mb-2 flex flex-wrap gap-1.5">
          {dests.map((d) => (
            <Chip key={d.code} selected onClick={() => setDests(dests.filter((x) => x.code !== d.code))} aria-label={`Usuń ${d.name}`}>
              {d.name} <X className="size-3.5" aria-hidden="true" />
            </Chip>
          ))}
        </div>
        <div className="max-w-md">
          <PlacePicker value={null} onSelect={(p) => !dests.some((d) => d.code === p.code) && setDests([...dests, { code: p.code, name: p.name }])} placeholder="Dodaj miasto, np. Lizbona" />
        </div>
      </div>
      <div className="flex flex-wrap gap-1.5">
        <Chip selected={!oneWay} onClick={() => setOneWay(false)}>
          Tam i z powrotem
        </Chip>
        <Chip selected={oneWay} onClick={() => setOneWay(true)}>
          W jedną stronę
        </Chip>
      </div>
      <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
        {!oneWay && (
          <>
            <label className="flex flex-col gap-1 text-sm">
              Min. dni
              <Input inputMode="numeric" value={minDays} onChange={num(setMinDays)} placeholder="dowolnie" />
            </label>
            <label className="flex flex-col gap-1 text-sm">
              Maks. dni
              <Input inputMode="numeric" value={maxDays} onChange={num(setMaxDays)} placeholder="dowolnie" />
            </label>
          </>
        )}
        <label className="flex flex-col gap-1 text-sm">
          Wylot od
          <Input type="date" value={dateFrom} onChange={(e) => setDateFrom(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Wylot do
          <Input type="date" value={dateTo} min={dateFrom || undefined} onChange={(e) => setDateTo(e.target.value)} />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Cena do (zł, 1 os.)
          <Input inputMode="numeric" value={maxPrice} onChange={num(setMaxPrice)} placeholder="bez limitu" />
        </label>
        <label className="flex flex-col gap-1 text-sm">
          Min. % taniej niż zwykle
          <Input inputMode="numeric" value={minDiscount} onChange={num(setMinDiscount)} placeholder="bez progu" />
        </label>
        <label className="flex flex-col gap-1 text-sm sm:col-span-2">
          Nazwa (opcjonalnie)
          <Input value={name} onChange={(e) => setName(e.target.value)} placeholder="np. Ferie w ciepłym kraju" maxLength={120} />
        </label>
      </div>
      <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
        <Toggle label="Tylko bez przesiadek" checked={direct} onChange={setDirect} />
        <Toggle label="Bez nocnych lotów (wylot 0:00–6:00)" checked={noNight} onChange={setNoNight} />
      </div>
      {save.isError && <p className="text-sm text-destructive">{(save.error as Error).message}</p>}
      <div className="flex gap-2">
        <Button type="submit" disabled={save.isPending || origins.length === 0}>
          Zapisz alert
        </Button>
        <Button type="button" variant="ghost" onClick={onClose}>
          Anuluj
        </Button>
      </div>
    </form>
  );
}
