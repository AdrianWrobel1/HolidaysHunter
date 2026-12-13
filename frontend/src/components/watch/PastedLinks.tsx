'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { ExternalLink, Link2, Loader2, RefreshCw, TrendingDown, TrendingUp, X } from 'lucide-react';
import { useState, type FormEvent } from 'react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { formatAgo, formatDateRange, formatNights, formatPrice, providerLabel } from '@/lib/format';
import { addDaysIso, addLinkWatch, checkLinkWatch, deleteLinkWatch, fetchLinkWatches, type LinkWatch } from '@/lib/vacation';
import { cn } from '@/lib/utils';

const MATCH_NOTE: Record<string, string> = {
  exact: 'ta sama oferta jest w naszej bazie',
  same_trip: 'ten sam hotel i termin w naszej bazie',
  same_hotel: 'link do hotelu: pilnujemy najtańszego terminu',
  page: 'cena odczytana ze strony biura',
  page_hint: 'cena ze strony biura, bez szczegółów',
};

function returnDate(w: LinkWatch): string | null {
  return w.departure_date && w.nights ? addDaysIso(w.departure_date, w.nights) : null;
}

/** Wklej link z ITAKA / TUI / Rainbow / Wakacje.pl i obserwuj cenę tej oferty. */
export function PastedLinks() {
  const qc = useQueryClient();
  const q = useQuery({ queryKey: ['link-watches'], queryFn: fetchLinkWatches });
  const [url, setUrl] = useState('');
  const [target, setTarget] = useState('');
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ['link-watches'] });
    qc.invalidateQueries({ queryKey: ['watchlist'] });
  };
  const add = useMutation({
    mutationFn: () => addLinkWatch(url.trim(), target ? Number(target) : null),
    onSuccess: () => {
      setUrl('');
      setTarget('');
      refresh();
    },
  });
  const check = useMutation({ mutationFn: checkLinkWatch, onSuccess: refresh });
  const remove = useMutation({ mutationFn: deleteLinkWatch, onSuccess: refresh });
  const submit = (e: FormEvent) => {
    e.preventDefault();
    if (url.trim()) add.mutate();
  };
  const items = q.data ?? [];

  return (
    <section className="flex flex-col gap-2" aria-labelledby="pasted-links">
      <h2 id="pasted-links" className="text-[15px] font-semibold">
        Wklej link i obserwuj
      </h2>
      <form onSubmit={submit} className="flex flex-col gap-2 rounded-2xl border border-border bg-card p-3">
        <label htmlFor="link-url" className="text-xs text-muted-foreground">
          Znalazłeś ofertę w ITAKA, TUI, Rainbow albo Wakacje.pl? Wklej adres, a my będziemy pilnować jej ceny.
        </label>
        <div className="flex flex-col gap-2 sm:flex-row">
          <Input
            id="link-url"
            inputMode="url"
            placeholder="https://www.itaka.pl/wczasy/…"
            value={url}
            onChange={(e) => setUrl(e.target.value)}
            className="flex-1"
          />
          <Input
            aria-label="Cel cenowy za osobę (opcjonalnie)"
            inputMode="numeric"
            placeholder="cel zł/os. (opcja)"
            value={target}
            onChange={(e) => setTarget(e.target.value.replace(/[^\d]/g, ''))}
            className="sm:w-40"
          />
          <Button type="submit" disabled={!url.trim() || add.isPending}>
            {add.isPending ? <Loader2 className="animate-spin" aria-hidden="true" /> : <Link2 aria-hidden="true" />}
            Obserwuj
          </Button>
        </div>
        {add.isError && (
          <p role="alert" className="text-sm text-destructive">
            {(add.error as Error).message}
          </p>
        )}
        {add.isSuccess && (
          <p className="text-sm text-muted-foreground">
            {add.data.created ? 'Dodane.' : 'Ten link już obserwujesz.'} {add.data.status_label}
            {add.data.match_kind ? `: ${MATCH_NOTE[add.data.match_kind] ?? ''}` : ''}.
          </p>
        )}
      </form>

      {q.isPending ? (
        <div className="h-20 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />
      ) : q.isError ? (
        <p role="alert" className="rounded-2xl border border-border bg-card p-4 text-sm text-muted-foreground">
          Nie udało się pobrać obserwowanych linków.
        </p>
      ) : items.length === 0 ? null : (
        <ul className="flex flex-col gap-2">
          {items.map((w) => {
            const ret = returnDate(w);
            const price = w.last_price_per_person;
            const down = w.change_pct !== null && w.change_pct < 0;
            const up = w.change_pct !== null && w.change_pct > 0;
            const belowTarget = w.target_price_per_person && price && Number(price) <= Number(w.target_price_per_person);
            const name = w.hotel_name || w.title || providerLabel(w.provider);
            return (
              <li key={w.id} className="flex items-start gap-3 rounded-2xl border border-border bg-card p-3 pr-1.5">
                <div className="flex min-w-0 flex-1 flex-col gap-0.5">
                  {w.offer ? (
                    <Link href={`/oferta/${w.offer.id}`} className="truncate text-[15px] font-semibold hover:underline">
                      {name}
                    </Link>
                  ) : (
                    <span className="truncate text-[15px] font-semibold">{name}</span>
                  )}
                  <span className="truncate text-xs text-muted-foreground">
                    {providerLabel(w.provider)}
                    {w.country && ` · ${w.country}`}
                    {w.departure_date && ret && ` · ${formatDateRange(w.departure_date, ret)}`}
                    {w.nights && ` · ${formatNights(w.nights)}`}
                    {w.departure_city && ` · z ${w.departure_city}`}
                  </span>
                  <span className="tabular flex flex-wrap items-center gap-x-2 text-[13px]">
                    {price ? (
                      <span>
                        <b>{formatPrice(price)}</b>/os.
                      </span>
                    ) : (
                      <span className="text-muted-foreground">brak ceny</span>
                    )}
                    {(down || up) && (
                      <span className={cn('inline-flex items-center gap-0.5 text-xs font-semibold', down ? 'text-value' : 'text-destructive')}>
                        {down ? <TrendingDown className="size-3.5" aria-hidden="true" /> : <TrendingUp className="size-3.5" aria-hidden="true" />}
                        {w.change_pct! > 0 ? '+' : ''}
                        {w.change_pct}% od dodania
                      </span>
                    )}
                    {w.min_price_per_person && w.prices.length > 1 && (
                      <span className="text-xs text-muted-foreground">min. {formatPrice(w.min_price_per_person)}</span>
                    )}
                    {w.target_price_per_person && (
                      <span className={cn('text-xs', belowTarget ? 'font-semibold text-value' : 'text-muted-foreground')}>
                        cel {formatPrice(w.target_price_per_person)}
                      </span>
                    )}
                  </span>
                  <span
                    className={cn(
                      'text-xs',
                      w.status === 'gone' ? 'text-destructive' : w.status === 'pending' ? 'text-muted-foreground' : 'text-primary',
                    )}
                  >
                    {w.status_label}
                    {w.match_kind && MATCH_NOTE[w.match_kind] ? ` · ${MATCH_NOTE[w.match_kind]}` : ''}
                    {w.last_checked_at && ` · sprawdzone ${formatAgo(w.last_checked_at)}`}
                  </span>
                  {w.last_error && <span className="text-xs text-muted-foreground">{w.last_error}</span>}
                </div>
                <div className="flex flex-none flex-col items-center">
                  <a
                    href={w.url}
                    target="_blank"
                    rel="noopener noreferrer"
                    aria-label="Otwórz ofertę u biura"
                    className="flex size-9 items-center justify-center rounded-full text-muted-foreground hover:text-foreground"
                  >
                    <ExternalLink className="size-4" aria-hidden="true" />
                  </a>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label="Sprawdź teraz"
                    className="text-muted-foreground"
                    disabled={check.isPending}
                    onClick={() => check.mutate(w.id)}
                  >
                    <RefreshCw className={cn(check.isPending && check.variables === w.id && 'animate-spin')} aria-hidden="true" />
                  </Button>
                  <Button
                    variant="ghost"
                    size="icon"
                    aria-label={`Przestań obserwować ${name}`}
                    className="text-muted-foreground"
                    disabled={remove.isPending}
                    onClick={() => remove.mutate(w.id)}
                  >
                    <X aria-hidden="true" />
                  </Button>
                </div>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
