'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { Trophy } from 'lucide-react';

import { fetchHotelScore } from '@/lib/api';
import { formatPrice, formatRating } from '@/lib/format';
import { hotelHref, type RankedHotel } from '@/lib/hotelRanking';
import { PartBars, ScoreBadge, Warnings } from './HotelParts';

const pl1 = (x: number) => x.toLocaleString('pl-PL', { minimumFractionDigits: 1, maximumFractionDigits: 1 });
const day = (iso: string) => new Date(iso).toLocaleDateString('pl-PL', { day: 'numeric', month: 'long', year: 'numeric' });

/** Na stronie hotelu: ocena HH z wyjaśnieniem, miejsce w rankingu, opinie, historia ocen i lepsze alternatywy. */
export function HotelScoreSection({ name, country }: { name: string; country: string }) {
  const q = useQuery({
    queryKey: ['hotel-score', name, country],
    queryFn: () => fetchHotelScore(name, country),
    enabled: Boolean(name && country),
    staleTime: 5 * 60_000,
    retry: 0,
  });
  if (q.isPending) return <div className="h-48 animate-pulse rounded-2xl border border-border bg-card" />;
  if (q.isError || !q.data) return null;
  const { hotel: h, country_size, region_size, neighbours, cheaper_better } = q.data;

  return (
    <section className="flex flex-col gap-4 rounded-2xl border border-border bg-card p-4 lg:p-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-3">
          <ScoreBadge score={h.score} size="lg" />
          <div>
            <h2 className="text-lg font-bold leading-tight">Ocena hotelu: {h.score_label.toLowerCase()}</h2>
            <p className="text-sm text-muted-foreground">
              <Trophy className="mr-1 inline size-3.5 align-[-2px]" aria-hidden="true" />
              #{h.rank_country} z {country_size} w kraju {h.country}
              {h.region && region_size ? ` · #${h.rank_region} z ${region_size} w regionie ${h.region}` : ''}
            </p>
          </div>
        </div>
        <Link href={`/hotele?${new URLSearchParams({ kraj: h.country, ...(h.region ? { region: h.region } : {}) })}`} className="text-sm font-semibold text-primary hover:underline">
          Ranking hoteli w okolicy →
        </Link>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <div className="flex flex-col gap-3">
          <h3 className="text-sm font-semibold">Z czego wynika ocena</h3>
          <PartBars parts={h.parts} explain />
          {h.peer_median_ppn !== null && (
            <p className="text-xs text-muted-foreground">
              Ten hotel: ok. {formatPrice(h.median_ppn)} za noc od osoby, porównywalne hotele ({h.peer_label}): {formatPrice(h.peer_median_ppn)}.
            </p>
          )}
        </div>

        <div className="flex flex-col gap-3">
          <h3 className="text-sm font-semibold">Co mówią goście</h3>
          {h.sources.length ? (
            <ul className="flex flex-col gap-1 text-sm">
              {h.sources.map((s) => (
                <li key={s.source} className="flex justify-between gap-2">
                  <span>{s.label}</span>
                  <span className="tabular font-semibold">
                    {formatRating(s.rating)}
                    {s.review_count ? <span className="font-normal text-muted-foreground"> · {s.review_count.toLocaleString('pl-PL')} opinii</span> : null}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">Żadne biuro nie pokazuje ocen gości tego hotelu.</p>
          )}
          {h.categories.length > 0 && (
            <div className="grid grid-cols-2 gap-x-4 gap-y-1 text-xs">
              {h.categories.map((c) => (
                <div key={c.key} className="flex justify-between">
                  <span className="text-muted-foreground">{c.label}</span>
                  <span className={c.score <= 7 ? 'tabular font-semibold text-amber-600' : 'tabular font-semibold'}>{pl1(c.score)}</span>
                </div>
              ))}
              <p className="col-span-2 text-[11px] text-muted-foreground">Oceny szczegółowe gości wg ITAKI{h.positive_pct !== null ? ` · ${h.positive_pct}% poleca` : ''}.</p>
            </div>
          )}
          {h.trends.length > 0 && (
            <ul className="flex flex-col gap-1 text-xs text-muted-foreground">
              {h.trends.map((t) => (
                <li key={t.source}>
                  {t.label}: {pl1(t.rating_from)} → <b className={t.dropping ? 'text-amber-600' : t.delta > 0 ? 'text-emerald-600' : ''}>{pl1(t.rating_to)}</b> od {day(t.since)}
                  {t.recent_avg !== null && ` · nowe opinie (${t.recent_count}) średnio ${pl1(t.recent_avg)}`}
                </li>
              ))}
            </ul>
          )}
        </div>
      </div>

      {(h.highlights.length > 0 || h.warnings.length > 0) && (
        <div className="grid gap-3 lg:grid-cols-2">
          {h.highlights.length > 0 && (
            <div>
              <h3 className="mb-1 text-sm font-semibold">Mocne strony</h3>
              <ul className="flex flex-col gap-1 text-xs text-emerald-700 dark:text-emerald-400">
                {h.highlights.map((x) => (
                  <li key={x}>✓ {x}</li>
                ))}
              </ul>
            </div>
          )}
          {h.warnings.length > 0 && (
            <div>
              <h3 className="mb-1 text-sm font-semibold">Na co uważać</h3>
              <Warnings items={h.warnings} />
            </div>
          )}
        </div>
      )}

      {cheaper_better.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold">Lepiej ocenione i nie droższe</h3>
          <AltList items={cheaper_better} />
        </div>
      )}
      {neighbours.length > 0 && (
        <div>
          <h3 className="mb-2 text-sm font-semibold">Najlepsze hotele {h.region ? `w regionie ${h.region}` : `w kraju ${h.country}`}</h3>
          <AltList items={neighbours} />
        </div>
      )}
      <p className="text-[11px] text-muted-foreground">
        Historia ocen zbiera się od wdrożenia zakładki Hotele, więc trend spadku ocen pojawi się po kilku tygodniach.
        Remontów, sezonowego zamknięcia aquaparku czy klimatyzacji biura nie publikują w danych ofert – sprawdź to w opisie hotelu u biura.
      </p>
    </section>
  );
}

function AltList({ items }: { items: RankedHotel[] }) {
  return (
    <ul className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
      {items.map((x) => (
        <li key={x.name + x.country}>
          <Link href={hotelHref(x)} className="flex items-center gap-2 rounded-xl border border-border p-2 hover:bg-secondary/60">
            <ScoreBadge score={x.score} size="sm" />
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm font-semibold">{x.name}</span>
              <span className="block text-xs text-muted-foreground">
                {formatRating(x.rating) ?? 'brak ocen'} · od {formatPrice(x.min_pp)}
              </span>
            </span>
          </Link>
        </li>
      ))}
    </ul>
  );
}
