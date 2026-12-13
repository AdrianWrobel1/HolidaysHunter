'use client';

import Link from 'next/link';

import { formatPrice } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { CalendarCell } from '@/types/api';

const DAY = new Intl.DateTimeFormat('pl-PL', { weekday: 'short', day: 'numeric', month: 'short' });
const MONTH = new Intl.DateTimeFormat('pl-PL', { month: 'long', year: 'numeric' });

function quantile(sorted: number[], q: number) {
  if (!sorted.length) return 0;
  return sorted[Math.min(sorted.length - 1, Math.floor(q * sorted.length))];
}

/**
 * Najtańsza cena za osobę: wiersz = dzień wylotu, kolumna = lotnisko.
 * Zielone = najtańsze 20% wszystkich komórek, pogrubione = najtańsze w danym dniu.
 */
export function CalendarGrid({ cells, showHotel = false, emptyText }: { cells: CalendarCell[]; showHotel?: boolean; emptyText?: string }) {
  if (!cells.length) return <p className="rounded-2xl border border-dashed border-input bg-card p-5 text-sm text-muted-foreground">{emptyText ?? 'Brak terminów.'}</p>;
  const airports = Array.from(new Set(cells.map((c) => c.airport))).sort();
  const dates = Array.from(new Set(cells.map((c) => c.date))).sort();
  const at = new Map(cells.map((c) => [`${c.date}|${c.airport}`, c]));
  const prices = cells.map((c) => c.min_pp).sort((a, b) => a - b);
  const cheap = quantile(prices, 0.2);
  const pricey = quantile(prices, 0.8);
  const monthStarts = new Set(dates.filter((d, i) => i === 0 || d.slice(0, 7) !== dates[i - 1].slice(0, 7)));

  return (
    <div className="overflow-x-auto rounded-2xl border border-border bg-card">
      <table className="tabular w-full border-collapse text-sm">
        <thead>
          <tr className="border-b border-border">
            <th scope="col" className="sticky left-0 z-10 bg-card px-3 py-2 text-left text-xs font-semibold text-muted-foreground">
              Wylot
            </th>
            {airports.map((a) => (
              <th key={a} scope="col" className="whitespace-nowrap px-3 py-2 text-right text-xs font-semibold text-muted-foreground">
                {a}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {dates.map((d) => {
            const day = new Date(`${d}T12:00:00`);
            const month = MONTH.format(day);
            const header = monthStarts.has(d);
            const row = airports.map((a) => at.get(`${d}|${a}`));
            const rowMin = Math.min(...row.filter(Boolean).map((c) => c!.min_pp));
            return [
              header && (
                <tr key={`${d}-m`} className="bg-secondary/60">
                  <th colSpan={airports.length + 1} scope="colgroup" className="sticky left-0 px-3 py-1.5 text-left text-xs font-semibold capitalize">
                    {month}
                  </th>
                </tr>
              ),
              <tr key={d} className="border-b border-border last:border-0">
                <th scope="row" className="sticky left-0 z-10 whitespace-nowrap bg-card px-3 py-2 text-left text-xs font-medium">
                  {DAY.format(day)}
                </th>
                {row.map((c, i) =>
                  c ? (
                    <td key={airports[i]} className="p-0.5 text-right">
                      <Link
                        href={`/oferta/${c.offer_id}`}
                        title={`${c.hotel_name ?? ''}${c.nights ? ` · ${c.nights} nocy` : ''} · ${c.count} ofert`}
                        className={cn(
                          'flex flex-col items-end rounded-lg px-2.5 py-1.5 hover:bg-secondary',
                          c.min_pp <= cheap && 'bg-value/10 text-value',
                          c.min_pp >= pricey && prices.length > 4 && 'text-muted-foreground',
                          c.min_pp === rowMin && 'font-bold',
                        )}
                      >
                        <span>{formatPrice(c.min_pp)}</span>
                        {showHotel && c.hotel_name && <span className="max-w-36 truncate text-[10px] font-normal text-muted-foreground">{c.hotel_name}</span>}
                      </Link>
                    </td>
                  ) : (
                    <td key={airports[i]} className="px-3 py-2 text-right text-muted-foreground/50">
                      –
                    </td>
                  ),
                )}
              </tr>,
            ];
          })}
        </tbody>
      </table>
    </div>
  );
}

/** Kilka najtańszych terminów jako szybki skrót nad tabelą. */
export function CheapestDates({ cells, limit = 5 }: { cells: CalendarCell[]; limit?: number }) {
  const top = [...cells].sort((a, b) => a.min_pp - b.min_pp).slice(0, limit);
  if (!top.length) return null;
  return (
    <ol className="flex gap-2 overflow-x-auto pb-1 [scrollbar-width:none]" aria-label="Najtańsze terminy">
      {top.map((c, i) => (
        <li key={`${c.date}-${c.airport}`} className="flex-none">
          <Link href={`/oferta/${c.offer_id}`} className={cn('flex flex-col rounded-xl border border-border bg-card px-3 py-2 text-sm hover:shadow-sm', i === 0 && 'border-value')}>
            <span className="tabular font-bold text-value">{formatPrice(c.min_pp)}</span>
            <span className="text-xs">{DAY.format(new Date(`${c.date}T12:00:00`))} · {c.airport}</span>
            {c.hotel_name && <span className="max-w-40 truncate text-[11px] text-muted-foreground">{c.hotel_name}</span>}
          </Link>
        </li>
      ))}
    </ol>
  );
}
