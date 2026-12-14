'use client';

import { keepPreviousData, useInfiniteQuery } from '@tanstack/react-query';
import { ChevronDown, Search } from 'lucide-react';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useEffect, useState } from 'react';

import { PageShell } from '@/components/app/PageShell';
import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { fetchHotelRanking } from '@/lib/api';
import { formatPrice } from '@/lib/format';
import {
  parseHotelFilters,
  rankingApiParams,
  serializeHotelFilters,
  SORTS,
  type HotelFilters,
} from '@/lib/hotelRanking';
import { HotelRankCard, HotelRankCardSkeleton } from './HotelParts';

const PAGE = 30;
const selectCls = 'h-9 shrink-0 rounded-full border border-input bg-card px-3 text-[13px] text-foreground';

/** Jak liczymy ocenę – po ludzku, z tymi samymi wagami co backend. */
function HowWeScore() {
  const [open, setOpen] = useState(false);
  return (
    <section className="rounded-2xl border border-border bg-card">
      <button type="button" onClick={() => setOpen(!open)} className="flex w-full items-center justify-between gap-2 px-4 py-3 text-left text-sm font-semibold" aria-expanded={open}>
        Jak liczymy ocenę hotelu (0–100)?
        <ChevronDown className={open ? 'size-4 rotate-180 transition-transform' : 'size-4 transition-transform'} aria-hidden="true" />
      </button>
      {open && (
        <div className="flex flex-col gap-2 border-t border-border px-4 py-3 text-sm text-foreground/90">
          <p>Tylko z prawdziwych danych, które zbieramy z biur i map. Nic nie jest zgadywane.</p>
          <ul className="list-disc space-y-1 pl-5 text-[13px]">
            <li><b>Opinie gości – 45%.</b> Średnia ocen z biur (ITAKA, TUI/TripAdvisor, Rainbow, Exim/TrustYou...). Hotel z 3 opiniami nie wygra z hotelem z 800 opiniami: mało opinii przyciąga ocenę do średniej 7,5.</li>
            <li><b>Cena do standardu – 25%.</b> Cena za noc od osoby w porównaniu z hotelami o tych samych gwiazdkach w tym samym kraju.</li>
            <li><b>Okazje teraz – 10%.</b> Czy któraś z ofert jest wyraźnie tańsza niż zwykle (Deal Score).</li>
            <li><b>Położenie – 10%.</b> Odległość do plaży i czas transferu z lotniska (OpenStreetMap).</li>
            <li><b>Wybór terminów – 10%.</b> Ile wariantów i ile biur sprzedaje hotel – łatwiej trafić w swój termin i porównać ceny.</li>
          </ul>
          <p className="text-[13px] text-muted-foreground">
            Gdy czegoś nie wiemy (np. plaża jeszcze niezmierzona), ta część się nie liczy, a reszta waży proporcjonalnie więcej.
            Ostrzeżenia (spadająca ocena, słabe jedzenie wg gości, daleko do plaży, rozbieżne oceny w biurach) widać na karcie hotelu.
          </p>
        </div>
      )}
    </section>
  );
}

/** Zakładka Hotele: ranking wszystkich hoteli, które da się teraz kupić. */
export function HotelsScreen() {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const f = parseHotelFilters(new URLSearchParams(sp.toString()));
  const [text, setText] = useState(f.q ?? '');

  const set = (patch: Partial<HotelFilters>) => {
    const next = { ...f, ...patch };
    if (patch.country !== undefined && patch.country !== f.country) next.region = undefined;
    const qs = serializeHotelFilters(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };

  // wyszukiwanie po nazwie z małym opóźnieniem
  useEffect(() => {
    const t = setTimeout(() => {
      if ((text.trim() || undefined) !== f.q) set({ q: text.trim() || undefined });
    }, 350);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [text]);

  const q = useInfiniteQuery({
    queryKey: ['hotel-ranking', serializeHotelFilters(f)],
    queryFn: ({ pageParam }) => fetchHotelRanking(rankingApiParams(f, pageParam, PAGE)),
    initialPageParam: 0,
    getNextPageParam: (last, all) => {
      const loaded = all.reduce((n, p) => n + p.items.length, 0);
      return loaded < last.total ? loaded : undefined;
    },
    placeholderData: keepPreviousData,
    staleTime: 5 * 60_000,
  });

  const first = q.data?.pages[0];
  const items = q.data?.pages.flatMap((p) => p.items) ?? [];
  const sortInfo = SORTS.find((s) => s.value === f.sort);
  const ranked = f.sort === 'score' && !f.q;

  return (
    <PageShell
      title="Hotele"
      description="Ranking hoteli, które masz teraz w ofertach biur: opinie gości, cena do standardu, położenie i okazje w jednej ocenie."
    >
      <div className="flex flex-col gap-4">
        <HowWeScore />

        {/* kraje */}
        <div className="-mx-4 flex gap-1.5 overflow-x-auto px-4 pb-1 lg:mx-0 lg:flex-wrap lg:px-0">
          <Chip selected={!f.country} onClick={() => set({ country: undefined })}>
            Wszystkie {first ? `(${first.hotels_total})` : ''}
          </Chip>
          {first?.countries.map((c) => (
            <Chip key={c.country} selected={f.country === c.country} onClick={() => set({ country: c.country })} title={`od ${formatPrice(c.min_pp)} / os.`}>
              {c.country} <span className="text-[11px] opacity-70">{c.hotels}</span>
            </Chip>
          ))}
        </div>

        {f.country && first && first.regions.length > 1 && (
          <div className="-mx-4 flex gap-1.5 overflow-x-auto px-4 pb-1 lg:mx-0 lg:flex-wrap lg:px-0">
            <Chip className="h-8 text-xs" selected={!f.region} onClick={() => set({ region: undefined })}>
              Cały kraj
            </Chip>
            {first.regions.map((r) => (
              <Chip key={r.region} className="h-8 text-xs" selected={f.region === r.region} onClick={() => set({ region: r.region })}>
                {r.region} <span className="opacity-70">{r.hotels}</span>
              </Chip>
            ))}
          </div>
        )}

        {/* filtry */}
        <label className="relative w-full lg:hidden">
          <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
          <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Szukaj hotelu lub miejscowości" className="h-9 rounded-full pl-9" aria-label="Szukaj hotelu" />
        </label>
        {/* telefon: filtry w jednym przewijanym rzędzie; komputer: zawijane */}
        <div className="-mx-4 flex items-center gap-2 overflow-x-auto px-4 pb-1 lg:mx-0 lg:flex-wrap lg:overflow-visible lg:px-0">
          <label className="relative hidden min-w-48 flex-1 lg:block lg:max-w-xs">
            <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
            <Input value={text} onChange={(e) => setText(e.target.value)} placeholder="Szukaj hotelu lub miejscowości" className="h-9 rounded-full pl-9" aria-label="Szukaj hotelu" />
          </label>
          <select className={selectCls} value={f.sort} onChange={(e) => set({ sort: e.target.value as HotelFilters['sort'] })} aria-label="Sortuj">
            {SORTS.map((s) => (
              <option key={s.value} value={s.value}>
                {s.label}
              </option>
            ))}
          </select>
          <select className={selectCls} value={f.stars ?? ''} onChange={(e) => set({ stars: e.target.value ? Number(e.target.value) : undefined })} aria-label="Gwiazdki">
            <option value="">Gwiazdki: dowolne</option>
            <option value="3">3★ i więcej</option>
            <option value="4">4★ i więcej</option>
            <option value="5">5★</option>
          </select>
          <select className={selectCls} value={f.rating ?? ''} onChange={(e) => set({ rating: e.target.value ? Number(e.target.value) : undefined })} aria-label="Ocena gości">
            <option value="">Ocena gości: dowolna</option>
            <option value="7.5">od 7,5</option>
            <option value="8">od 8,0</option>
            <option value="8.5">od 8,5</option>
            <option value="9">od 9,0</option>
          </select>
          <select className={selectCls} value={f.maxPp ?? ''} onChange={(e) => set({ maxPp: e.target.value ? Number(e.target.value) : undefined })} aria-label="Cena od osoby">
            <option value="">Cena: dowolna</option>
            {[2000, 3000, 4000, 5000, 7000].map((v) => (
              <option key={v} value={v}>
                do {formatPrice(v)} / os.
              </option>
            ))}
          </select>
          <select className={selectCls} value={f.beach ?? ''} onChange={(e) => set({ beach: e.target.value ? Number(e.target.value) : undefined })} aria-label="Plaża">
            <option value="">Plaża: dowolnie</option>
            <option value="200">przy plaży (200 m)</option>
            <option value="500">do 500 m</option>
            <option value="1000">do 1 km</option>
          </select>
          <Chip selected={f.ai} onClick={() => set({ ai: !f.ai })}>All inclusive</Chip>
          <Chip selected={f.kids} onClick={() => set({ kids: !f.kids })}>Dla dzieci</Chip>
          <Chip selected={f.safe} onClick={() => set({ safe: !f.safe })} title="Ukryj hotele ze spadającą oceną, słabym jedzeniem wg gości lub rozbieżnymi ocenami">
            Bez ostrzeżeń
          </Chip>
        </div>

        <p className="text-xs text-muted-foreground">
          {first ? `${first.total} ${first.total === 1 ? 'hotel' : 'hoteli'}` : 'Liczę ranking…'}
          {sortInfo && f.sort !== 'score' ? ` · ${sortInfo.hint}` : ''}
          {' · tylko hotele z ofertami do kupienia; ukryte hotele i kraje z czarnej listy pomijamy'}
        </p>

        {q.isError && (
          <p className="rounded-2xl border border-border bg-card p-4 text-sm">{q.error.message}</p>
        )}

        <div className="flex flex-col gap-3">
          {q.isPending
            ? Array.from({ length: 4 }, (_, i) => <HotelRankCardSkeleton key={i} />)
            : items.map((h, i) => (
                <HotelRankCard
                  key={`${h.name}|${h.country}`}
                  h={h}
                  position={ranked ? (f.region ? h.rank_region ?? i + 1 : f.country ? h.rank_country : i + 1) : undefined}
                  showCountryRank={!f.country}
                />
              ))}
          {first && first.total === 0 && (
            <p className="rounded-2xl border border-border bg-card p-5 text-sm text-muted-foreground">
              Żaden hotel nie pasuje do filtrów. Spróbuj poluzować cenę albo ocenę.
            </p>
          )}
        </div>

        {q.hasNextPage && (
          <Button variant="outline" className="self-center" disabled={q.isFetchingNextPage} onClick={() => q.fetchNextPage()}>
            {q.isFetchingNextPage ? 'Ładuję…' : 'Pokaż więcej hoteli'}
          </Button>
        )}
      </div>
    </PageShell>
  );
}
