'use client';

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useEffect, useMemo, useState } from 'react';
import { BookmarkCheck, BookmarkPlus, ChevronDown, Search, SlidersHorizontal } from 'lucide-react';

import { OfferListCard, OfferListCardSkeleton } from '@/components/offers/OfferListCard';
import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Sheet } from '@/components/ui/sheet';
import { createTravelProfile, fetchFilterOptions, fetchOffers } from '@/lib/api';
import { filtersToProfile } from '@/lib/profiles';
import { countActive, parseFilters, serializeFilters, SORTS, summarize, toQueryParams, type SearchFilters, type SortKey } from '@/lib/searchParams';
import { FiltersSheet } from './FiltersSheet';
import { LAST_SEARCH_KEY } from './lastSearch';

const PAGE_SIZE = 20;
const offerWord = (n: number) =>
  n === 1 ? 'oferta' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'oferty' : 'ofert';

export function SearchScreen() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const filters = useMemo(() => parseFilters(new URLSearchParams(searchParams.toString())), [searchParams]);
  const [sheetOpen, setSheetOpen] = useState(false);
  const qc = useQueryClient();
  const save = useMutation({
    mutationFn: () => createTravelProfile(filtersToProfile(filters)),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['profiles'] }),
  });
  const savedKey = serializeFilters(filters);
  const [savedFor, setSavedFor] = useState<string | null>(null);
  const saved = savedFor === savedKey;

  // Zapamiętujemy ostatnie wyszukiwanie, żeby "Wróć" na stronie oferty wracało do tych samych filtrów.
  useEffect(() => {
    sessionStorage.setItem(LAST_SEARCH_KEY, savedKey ? `/?${savedKey}` : '/');
  }, [savedKey]);

  const update = (next: SearchFilters) => {
    const qs = serializeFilters(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };

  const options = useQuery({ queryKey: ['filter-options'], queryFn: fetchFilterOptions, staleTime: 10 * 60_000 });
  const query = useMemo(() => toQueryParams(filters), [filters]);
  const offers = useInfiniteQuery({
    queryKey: ['offers', query],
    queryFn: ({ pageParam }) => fetchOffers({ ...query, page: pageParam, page_size: PAGE_SIZE }),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page < last.total_pages ? last.page + 1 : undefined),
  });

  const list = offers.data?.pages.flatMap((p) => p.offers) ?? [];
  const total = offers.data?.pages[0]?.total ?? 0;
  const summary = summarize(filters);
  const active = countActive(filters);
  const hasAI = filters.meals.includes('all_inclusive');
  const cycleSort = () => {
    const keys = Object.keys(SORTS) as SortKey[];
    update({ ...filters, sort: keys[(keys.indexOf(filters.sort) + 1) % keys.length] });
  };

  return (
    <Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
      <button
        type="button"
        onClick={() => setSheetOpen(true)}
        className="flex w-full items-center gap-3 rounded-2xl border border-input bg-card px-3.5 py-3 text-left"
      >
        <Search className="size-5 flex-none text-muted-foreground" aria-hidden="true" />
        <span className="flex min-w-0 flex-col gap-0.5">
          <span className="truncate text-[15px] font-semibold">{summary.where}</span>
          <span className="truncate text-[13px] text-muted-foreground">{summary.details}</span>
        </span>
      </button>

      <div className="-mx-4 flex gap-2 overflow-x-auto px-4 py-3 [scrollbar-width:none]">
        <Chip selected onClick={cycleSort} aria-label={`Sortowanie: ${SORTS[filters.sort].label}. Zmień`}>
          {SORTS[filters.sort].label}
          <ChevronDown className="size-3.5" aria-hidden="true" />
        </Chip>
        <Chip onClick={() => setSheetOpen(true)} selected={active > 0}>
          <SlidersHorizontal className="size-3.5" aria-hidden="true" />
          Filtry{active > 0 && ` (${active})`}
        </Chip>
        <Chip
          selected={hasAI}
          onClick={() =>
            update({ ...filters, meals: hasAI ? filters.meals.filter((m) => m !== 'all_inclusive') : [...filters.meals, 'all_inclusive'] })
          }
        >
          All Inclusive
        </Chip>
        <Chip selected={filters.starsMin === 4} onClick={() => update({ ...filters, starsMin: filters.starsMin === 4 ? undefined : 4 })}>
          4★ i więcej
        </Chip>
      </div>

      <div className="flex items-center justify-between pb-1.5">
        <span className="text-sm font-semibold" aria-live="polite">
          {offers.isPending ? 'Szukam…' : `${total.toLocaleString('pl-PL')} ${offerWord(total)}`}
        </span>
        {active > 0 && (
          <Button
            variant="link"
            size="sm"
            className="px-0"
            disabled={saved || save.isPending}
            onClick={() => save.mutate(undefined, { onSuccess: () => setSavedFor(savedKey) })}
          >
            {saved ? <BookmarkCheck aria-hidden="true" /> : <BookmarkPlus aria-hidden="true" />}
            {saved ? 'Zapisano w Obserwowanych' : save.isError ? 'Nie udało się, spróbuj ponownie' : 'Zapisz wyszukiwanie'}
          </Button>
        )}
      </div>

      {offers.isError ? (
        <div role="alert" className="rounded-2xl border border-border bg-card p-5 text-sm">
          <p className="font-semibold">Nie udało się pobrać ofert.</p>
          <p className="mt-1 text-muted-foreground">Sprawdź, czy serwer działa, i spróbuj ponownie.</p>
          <Button variant="outline" size="sm" className="mt-3" onClick={() => offers.refetch()}>
            Spróbuj ponownie
          </Button>
        </div>
      ) : offers.isPending ? (
        <div className="flex flex-col gap-3">
          <OfferListCardSkeleton featured />
          <OfferListCardSkeleton />
          <OfferListCardSkeleton />
        </div>
      ) : list.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-input bg-card p-5 text-sm text-muted-foreground">
          Brak ofert dla tych filtrów. Spróbuj poszerzyć termin albo usunąć część filtrów.
        </div>
      ) : (
        <ul className="flex flex-col gap-3">
          {list.map((offer, i) => (
            <li key={offer.id}>
              <OfferListCard offer={offer} variant={i === 0 ? 'featured' : 'compact'} />
            </li>
          ))}
        </ul>
      )}

      {offers.hasNextPage && (
        <Button variant="outline" className="mt-4 w-full" onClick={() => offers.fetchNextPage()} disabled={offers.isFetchingNextPage}>
          {offers.isFetchingNextPage ? 'Ładuję…' : 'Pokaż więcej'}
        </Button>
      )}

      {sheetOpen && <FiltersSheet filters={filters} options={options.data} onApply={update} />}
    </Sheet>
  );
}
