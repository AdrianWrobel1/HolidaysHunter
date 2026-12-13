'use client';

import { useQuery } from '@tanstack/react-query';
import { useState } from 'react';
import { Search } from 'lucide-react';

import { FlightCard, FlightCardSkeleton, Grid } from './FlightCard';
import { AirportChips, Toggle } from './controls';

import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { type AnywhereParams, type FlightFare, fetchAnywhere, isoDay } from '@/lib/flights';

const LENGTHS = [
  { id: 'weekend', label: 'Weekend (2–4 dni)', min: 2, max: 4 },
  { id: 'week', label: 'Tydzień (5–9)', min: 5, max: 9 },
  { id: 'two', label: '2 tygodnie (10–16)', min: 10, max: 16 },
  { id: 'any', label: 'Dowolnie', min: undefined, max: undefined },
] as const;

/** „Dokądkolwiek”: najtańsze kierunki z wybranych lotnisk w danym okresie. */
export function AnywhereTab({ onCalendar, onWatch }: { onCalendar: (f: FlightFare) => void; onWatch: (f: FlightFare) => void }) {
  const today = new Date();
  const [origins, setOrigins] = useState<string[]>(['WAW']);
  const [from, setFrom] = useState(isoDay(new Date(today.getTime() + 7 * 86_400_000)));
  const [to, setTo] = useState(isoDay(new Date(today.getTime() + 60 * 86_400_000)));
  const [oneWay, setOneWay] = useState(false);
  const [len, setLen] = useState<(typeof LENGTHS)[number]['id']>('week');
  const [maxPrice, setMaxPrice] = useState('');
  const [direct, setDirect] = useState(false);
  const [noNight, setNoNight] = useState(false);
  const [sort, setSort] = useState<'price' | 'deal'>('price');
  const [params, setParams] = useState<AnywhereParams | null>(null);

  const q = useQuery({ queryKey: ['flights-anywhere', params], queryFn: () => fetchAnywhere(params!), enabled: params !== null, staleTime: 5 * 60_000 });

  const submit = (e?: React.FormEvent) => {
    e?.preventDefault();
    const l = LENGTHS.find((x) => x.id === len)!;
    setParams({
      origins: origins.length ? origins : ['WAW'],
      date_from: from,
      date_to: to,
      one_way: oneWay,
      min_days: oneWay ? undefined : l.min,
      max_days: oneWay ? undefined : l.max,
      max_price: Number(maxPrice) || undefined,
      direct,
      avoid_night: noNight,
      sort,
    });
  };

  return (
    <div className="flex flex-col gap-4">
      <form onSubmit={submit} className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
        <div>
          <p className="mb-1.5 text-sm font-semibold">Skąd</p>
          <AirportChips value={origins} onChange={setOrigins} />
        </div>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-4">
          <label className="flex flex-col gap-1 text-sm">
            Wylot od
            <Input type="date" value={from} min={isoDay(today)} onChange={(e) => setFrom(e.target.value)} />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Wylot do
            <Input type="date" value={to} min={from} onChange={(e) => setTo(e.target.value)} />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Cena do (zł, 1 os.)
            <Input inputMode="numeric" placeholder="bez limitu" value={maxPrice} onChange={(e) => setMaxPrice(e.target.value.replace(/\D/g, ''))} />
          </label>
          <label className="flex flex-col gap-1 text-sm">
            Sortuj
            <select className="h-11 rounded-lg border border-input bg-card px-3 text-sm" value={sort} onChange={(e) => setSort(e.target.value as 'price' | 'deal')}>
              <option value="price">Najtańsze</option>
              <option value="deal">Największa okazja</option>
            </select>
          </label>
        </div>
        <div className="flex flex-wrap gap-1.5">
          <Chip selected={oneWay} onClick={() => setOneWay(true)}>
            W jedną stronę
          </Chip>
          {LENGTHS.map((l) => (
            <Chip
              key={l.id}
              selected={!oneWay && len === l.id}
              onClick={() => {
                setOneWay(false);
                setLen(l.id);
              }}
            >
              {l.label}
            </Chip>
          ))}
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
          <Toggle label="Tylko bez przesiadek" checked={direct} onChange={setDirect} />
          <Toggle label="Bez nocnych lotów" checked={noNight} onChange={setNoNight} />
          <Button type="submit" className="ml-auto" disabled={q.isFetching}>
            <Search aria-hidden="true" />
            Szukaj kierunków
          </Button>
        </div>
      </form>

      {!params && <p className="text-sm text-muted-foreground">Wybierz lotniska i okres, a pokażę najtańszy lot do każdego miasta, z oceną, czy to okazja.</p>}
      {q.isError && <p className="text-sm text-destructive">{(q.error as Error).message}</p>}
      {q.isFetching && <Grid>{Array.from({ length: 6 }, (_, i) => <FlightCardSkeleton key={i} />)}</Grid>}
      {q.data && !q.isFetching && (
        <>
          <p className="text-sm text-muted-foreground">
            {q.data.items.length ? `${q.data.total_destinations} kierunków, pokazuję ${q.data.items.length}. ` : 'Brak lotów przy tych filtrach. '}
            {q.data.source_note}
          </p>
          <Grid>
            {q.data.items.map((f) => (
              <FlightCard key={f.key} fare={f} onCalendar={onCalendar} onWatch={onWatch} />
            ))}
          </Grid>
        </>
      )}
    </div>
  );
}
