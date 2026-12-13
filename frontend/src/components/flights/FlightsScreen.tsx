'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useState } from 'react';
import { Bell, CalendarDays, Globe2, KeyRound, RefreshCw, Sparkles } from 'lucide-react';

import { AnywhereTab } from './AnywhereTab';
import { CalendarTab } from './CalendarTab';
import { FlightCard, FlightCardSkeleton, Grid } from './FlightCard';
import { AirportChips, Toggle } from './controls';
import { WatchesTab, type WatchDraft } from './WatchesTab';

import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { type FlightFare, fetchFlightDeals, fetchFlightsStatus, refreshFlights } from '@/lib/flights';
import { formatAgo } from '@/lib/format';
import { cn } from '@/lib/utils';

export type FlightsTab = 'okazje' | 'dokad' | 'kalendarz' | 'alerty';

const TABS: { id: FlightsTab; label: string; icon: typeof Sparkles }[] = [
  { id: 'okazje', label: 'Okazje', icon: Sparkles },
  { id: 'dokad', label: 'Dokądkolwiek', icon: Globe2 },
  { id: 'kalendarz', label: 'Kalendarz cen', icon: CalendarDays },
  { id: 'alerty', label: 'Alerty', icon: Bell },
];

/** Loty: okazje vs zwykła cena, wyszukiwanie „dokądkolwiek”, kalendarz cen i alerty na Telegram. */
export function FlightsScreen() {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const raw = sp.get('widok');
  const tab: FlightsTab = TABS.some((t) => t.id === raw) ? (raw as FlightsTab) : 'okazje';
  const [draft, setDraft] = useState<WatchDraft | null>(null);

  const set = (patch: Record<string, string | undefined>) => {
    const next = new URLSearchParams(sp.toString());
    Object.entries(patch).forEach(([k, v]) => (v ? next.set(k, v) : next.delete(k)));
    router.replace(`${pathname}?${next.toString()}`, { scroll: false });
  };

  const status = useQuery({ queryKey: ['flights-status'], queryFn: fetchFlightsStatus, refetchInterval: (q) => (q.state.data?.collecting ? 10_000 : false) });

  const openCalendar = (f: FlightFare) =>
    set({ widok: 'kalendarz', z: f.origin, do: f.destination, miesiac: f.depart_date.slice(0, 7), powrot: f.return_date ? String(f.trip_days) : undefined });
  const openWatch = (f: FlightFare) => {
    setDraft({
      origins: [f.origin],
      destinations: [f.destination],
      destination_names: [f.destination_name],
      one_way: !f.return_date,
      max_price: Math.floor(f.price * 0.9),
      min_days: f.return_date ? Math.max(1, f.trip_days - 2) : null,
      max_days: f.return_date ? f.trip_days + 2 : null,
    });
    set({ widok: 'alerty' });
  };

  if (status.data && !status.data.enabled) return <NotConfigured />;

  return (
    <div className="flex flex-col gap-4">
      <div className="-mx-4 flex gap-2 overflow-x-auto px-4 pb-1 lg:mx-0 lg:px-0" role="tablist">
        {TABS.map(({ id, label, icon: Icon }) => (
          <Chip key={id} role="tab" aria-selected={tab === id} selected={tab === id} onClick={() => set({ widok: id })}>
            <Icon className="size-4" aria-hidden="true" />
            {label}
          </Chip>
        ))}
      </div>

      {tab === 'okazje' && <DealsTab onCalendar={openCalendar} onWatch={openWatch} />}
      {tab === 'dokad' && <AnywhereTab onCalendar={openCalendar} onWatch={openWatch} />}
      {tab === 'kalendarz' && <CalendarTab onWatch={openWatch} />}
      {tab === 'alerty' && <WatchesTab draft={draft} onDraftUsed={() => setDraft(null)} />}

      {status.data && <StatusLine />}
    </div>
  );
}

function StatusLine() {
  const qc = useQueryClient();
  const status = useQuery({ queryKey: ['flights-status'], queryFn: fetchFlightsStatus });
  const refresh = useMutation({
    mutationFn: refreshFlights,
    onSuccess: () => setTimeout(() => qc.invalidateQueries({ queryKey: ['flights-status'] }), 1500),
  });
  const s = status.data;
  if (!s) return null;
  return (
    <div className="flex flex-wrap items-center gap-x-3 gap-y-1 border-t border-border pt-3 text-xs text-muted-foreground">
      <span>
        Ceny z Aviasales, czyli z wyszukiwań innych osób z ostatnich dni (wiek ceny jest na każdej karcie), za 1 dorosłego. Baza: {s.fares_stored.toLocaleString('pl-PL')} cen na {s.routes} trasach
        {s.last_observed_at ? `, ostatnie pobranie ${formatAgo(s.last_observed_at)}` : ''}. Lotniska: {s.origins.join(', ')}, co {Math.round(s.interval_minutes / 60)} h.
      </span>
      <Button size="sm" variant="ghost" className="h-7 px-2 text-xs" disabled={s.collecting || refresh.isPending} onClick={() => refresh.mutate()}>
        <RefreshCw className={cn('size-3.5', s.collecting && 'animate-spin')} aria-hidden="true" />
        {s.collecting ? 'Pobieram…' : 'Pobierz teraz'}
      </Button>
      {s.last_collect?.errors && s.last_collect.errors.length > 0 && (
        <span className="text-notice">Ostatnie pobranie: {s.last_collect.errors.length} błędów (np. {s.last_collect.errors[0]})</span>
      )}
    </div>
  );
}

function DealsTab({ onCalendar, onWatch }: { onCalendar: (f: FlightFare) => void; onWatch: (f: FlightFare) => void }) {
  const [origins, setOrigins] = useState<string[]>([]);
  const [trip, setTrip] = useState<'all' | 'round' | 'one'>('all');
  const [maxPrice, setMaxPrice] = useState('');
  const [direct, setDirect] = useState(false);
  const [noNight, setNoNight] = useState(false);
  const [minScore, setMinScore] = useState(62);

  const q = useQuery({
    queryKey: ['flight-deals', origins, trip, maxPrice, direct, noNight, minScore],
    queryFn: () =>
      fetchFlightDeals({
        origins,
        one_way: trip === 'all' ? undefined : trip === 'one',
        max_price: Number(maxPrice) || undefined,
        direct,
        avoid_night: noNight,
        min_score: minScore,
      }),
  });

  return (
    <div className="flex flex-col gap-4">
      <p className="text-sm text-muted-foreground">
        Loty wyraźnie tańsze niż zwykle na danej trasie. „Zwykle” to mediana cen z ostatnich miesięcy dla tej samej trasy, długości wyjazdu i miesiąca wylotu.
      </p>
      <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
        <AirportChips value={origins} onChange={setOrigins} allLabel="Wszystkie lotniska" />
        <div className="flex flex-wrap items-center gap-2">
          {(
            [
              ['all', 'Wszystkie'],
              ['round', 'Tam i z powrotem'],
              ['one', 'W jedną stronę'],
            ] as const
          ).map(([v, l]) => (
            <Chip key={v} selected={trip === v} onClick={() => setTrip(v)}>
              {l}
            </Chip>
          ))}
          <Input inputMode="numeric" placeholder="Cena do (zł)" value={maxPrice} onChange={(e) => setMaxPrice(e.target.value.replace(/\D/g, ''))} className="h-9 w-36" aria-label="Cena maksymalna" />
        </div>
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2">
          <Toggle label="Tylko bez przesiadek" checked={direct} onChange={setDirect} />
          <Toggle label="Bez nocnych lotów" checked={noNight} onChange={setNoNight} />
          <label className="flex items-center gap-2 text-sm">
            Próg okazji
            <select className="h-9 rounded-lg border border-input bg-card px-2 text-sm" value={minScore} onChange={(e) => setMinScore(Number(e.target.value))}>
              <option value={56}>od 5% taniej</option>
              <option value={62}>od 10% taniej</option>
              <option value={74}>od 20% taniej</option>
              <option value={86}>od 30% taniej</option>
            </select>
          </label>
        </div>
      </div>

      {q.isError && <p className="text-sm text-destructive">{(q.error as Error).message}</p>}
      {q.isLoading && <Grid>{Array.from({ length: 6 }, (_, i) => <FlightCardSkeleton key={i} />)}</Grid>}
      {q.data && q.data.length === 0 && (
        <div className="rounded-2xl border border-dashed border-border p-6 text-sm text-muted-foreground">
          Na razie brak lotów wyraźnie tańszych niż zwykle przy tych filtrach. Historia cen zbiera się z każdym pobraniem, więc po kilku dniach okazji będzie więcej. W międzyczasie
          zajrzyj do „Dokądkolwiek”.
        </div>
      )}
      {q.data && q.data.length > 0 && (
        <Grid>
          {q.data.map((f) => (
            <FlightCard key={f.key} fare={f} onCalendar={onCalendar} onWatch={onWatch} />
          ))}
        </Grid>
      )}
    </div>
  );
}

function NotConfigured() {
  return (
    <div className="flex max-w-2xl flex-col gap-3 rounded-2xl border border-border bg-card p-6">
      <KeyRound className="size-6 text-primary" aria-hidden="true" />
      <h2 className="text-lg font-bold">Włącz loty: potrzebny darmowy klucz Travelpayouts</h2>
      <ol className="list-decimal space-y-1 pl-5 text-sm text-muted-foreground">
        <li>
          Załóż konto na{' '}
          <a className="text-primary underline" href="https://www.travelpayouts.com/" target="_blank" rel="noopener noreferrer">
            travelpayouts.com
          </a>{' '}
          i dołącz do programu Aviasales.
        </li>
        <li>W profilu skopiuj „API token” i swój marker (numer partnera).</li>
        <li>
          Dopisz do <code>backend/.env</code>: <code>TRAVELPAYOUTS_TOKEN=…</code> oraz <code>TRAVELPAYOUTS_MARKER=…</code>
        </li>
        <li>Uruchom ponownie backend. Pierwsze ceny pojawią się po około minucie.</li>
      </ol>
    </div>
  );
}
