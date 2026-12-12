'use client';

import { useInfiniteQuery, useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useEffect, useMemo, useState } from 'react';
import { BookmarkCheck, BookmarkPlus, LayoutGrid, List, PanelLeftClose, PanelLeftOpen, Search, SlidersHorizontal, X } from 'lucide-react';

import { OfferListCard, OfferListCardSkeleton } from '@/components/offers/OfferListCard';
import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Sheet } from '@/components/ui/sheet';
import { createTravelProfile, fetchFilterOptions, fetchOffers } from '@/lib/api';
import { mealLabel, providerLabel } from '@/lib/format';
import { usePrefs } from '@/lib/prefs';
import { filtersToProfile } from '@/lib/profiles';
import { countActive, parseFilters, serializeFilters, SORTS, summarize, toQueryParams, type SearchFilters, type SortKey } from '@/lib/searchParams';
import { cn } from '@/lib/utils';
import { FiltersPanel } from './FiltersPanel';
import { FiltersSheet } from './FiltersSheet';
import { LAST_SEARCH_KEY } from './lastSearch';

const DEFAULTS_APPLIED_KEY = 'hh-defaults-applied';
const offerWord = (n: number) =>
  n === 1 ? 'oferta' : n % 10 >= 2 && n % 10 <= 4 && (n % 100 < 12 || n % 100 > 14) ? 'oferty' : 'ofert';

/** Aktywne filtry jako małe "pigułki" z krzyżykiem (komputer). */
function activeTags(f: SearchFilters): { label: string; clear: Partial<SearchFilters> }[] {
  const tags: { label: string; clear: Partial<SearchFilters> }[] = [];
  if (f.query) tags.push({ label: `„${f.query}”`, clear: { query: undefined } });
  f.countries.forEach((c) => tags.push({ label: c, clear: { countries: f.countries.filter((x) => x !== c) } }));
  (f.regions ?? []).forEach((r) => tags.push({ label: r, clear: { regions: (f.regions ?? []).filter((x) => x !== r) } }));
  f.departureCities.forEach((c) => tags.push({ label: `z ${c}`, clear: { departureCities: f.departureCities.filter((x) => x !== c) } }));
  if (f.dateFrom || f.dateTo) tags.push({ label: `${f.dateFrom ?? '…'} – ${f.dateTo ?? '…'}`, clear: { dateFrom: undefined, dateTo: undefined } });
  if (f.nightsMin || f.nightsMax) tags.push({ label: `${f.nightsMin ?? '…'}–${f.nightsMax ?? '…'} nocy`, clear: { nightsMin: undefined, nightsMax: undefined } });
  if (f.priceMin || f.priceMax) tags.push({ label: `${f.priceMin ?? 0}–${f.priceMax ?? '∞'} zł/os.`, clear: { priceMin: undefined, priceMax: undefined } });
  if (f.dealMin) tags.push({ label: `okazja ${f.dealMin}+`, clear: { dealMin: undefined } });
  f.meals.forEach((m) => tags.push({ label: mealLabel(m), clear: { meals: f.meals.filter((x) => x !== m) } }));
  if (f.starsMin) tags.push({ label: `${f.starsMin}★+`, clear: { starsMin: undefined } });
  if (f.ratingMin) tags.push({ label: `ocena ${f.ratingMin}+`, clear: { ratingMin: undefined } });
  if (f.adults) tags.push({ label: `${f.adults} dor.`, clear: { adults: undefined } });
  if (f.children !== undefined) tags.push({ label: `${f.children} dzieci`, clear: { children: undefined } });
  f.providers.forEach((p) => tags.push({ label: providerLabel(p), clear: { providers: f.providers.filter((x) => x !== p) } }));
  return tags;
}

function SortSelect({ value, onChange, className }: { value: SortKey; onChange: (v: SortKey) => void; className?: string }) {
  return (
    <label className={cn('relative inline-flex items-center', className)}>
      <span className="sr-only">Sortowanie</span>
      <select
        value={value}
        onChange={(e) => onChange(e.target.value as SortKey)}
        className="h-9 appearance-none rounded-full border border-foreground bg-foreground pl-3 pr-8 text-[13px] font-semibold text-background outline-none focus-visible:ring-[3px] focus-visible:ring-ring/50"
      >
        {(Object.keys(SORTS) as SortKey[]).map((k) => (
          <option key={k} value={k}>
            {SORTS[k].label}
          </option>
        ))}
      </select>
      <svg className="pointer-events-none absolute right-3 size-3.5 text-background" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" aria-hidden="true">
        <path d="m6 9 6 6 6-6" />
      </svg>
    </label>
  );
}

export function SearchScreen() {
  const router = useRouter();
  const pathname = usePathname();
  const searchParams = useSearchParams();
  const filters = useMemo(() => parseFilters(new URLSearchParams(searchParams.toString())), [searchParams]);
  const [sheetOpen, setSheetOpen] = useState(false);
  const [prefs, setPrefs] = usePrefs();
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

  // Domyślne filtry z Ustawień: raz na otwarcie aplikacji, gdy wchodzisz na czystą wyszukiwarkę.
  useEffect(() => {
    if (searchParams.toString() || !prefs.defaultSearch || sessionStorage.getItem(DEFAULTS_APPLIED_KEY)) return;
    sessionStorage.setItem(DEFAULTS_APPLIED_KEY, '1');
    router.replace(`${pathname}?${prefs.defaultSearch}`, { scroll: false });
  }, [searchParams, prefs.defaultSearch, pathname, router]);

  const update = (next: SearchFilters) => {
    sessionStorage.setItem(DEFAULTS_APPLIED_KEY, '1');
    const qs = serializeFilters(next);
    router.replace(qs ? `${pathname}?${qs}` : pathname, { scroll: false });
  };
  const patch = (p: Partial<SearchFilters>) => update({ ...filters, ...p });

  const pageSize = prefs.pageSize || 24;
  const options = useQuery({ queryKey: ['filter-options'], queryFn: fetchFilterOptions, staleTime: 10 * 60_000 });
  const query = useMemo(() => toQueryParams(filters), [filters]);
  const offers = useInfiniteQuery({
    queryKey: ['offers', query, pageSize],
    queryFn: ({ pageParam }) => fetchOffers({ ...query, page: pageParam, page_size: pageSize }),
    initialPageParam: 1,
    getNextPageParam: (last) => (last.page < last.total_pages ? last.page + 1 : undefined),
  });

  const list = offers.data?.pages.flatMap((p) => p.offers) ?? [];
  const total = offers.data?.pages[0]?.total ?? 0;
  const summary = summarize(filters);
  const active = countActive(filters);
  const hasAI = filters.meals.includes('all_inclusive');
  const grid = prefs.resultsView === 'grid';
  const panelOpen = prefs.desktopFiltersOpen;
  const tags = activeTags(filters);

  // Zapisane wyszukiwanie (profil w backendzie) nie zna tych filtrów; nie udajemy, że je zapisało.
  const unsavable = [filters.query && 'nazwa', filters.ratingMin && 'ocena gości', filters.dealMin && 'ocena okazji'].filter(Boolean);
  const saveButton = active > 0 && (
    <Button
      title={unsavable.length ? `Usuń filtry: ${unsavable.join(', ')}, żeby zapisać (zapisane wyszukiwania ich jeszcze nie obsługują)` : undefined}
      variant="link"
      size="sm"
      className="px-0"
      disabled={saved || save.isPending || unsavable.length > 0}
      onClick={() => save.mutate(undefined, { onSuccess: () => setSavedFor(savedKey) })}
    >
      {saved ? <BookmarkCheck aria-hidden="true" /> : <BookmarkPlus aria-hidden="true" />}
      {saved
        ? 'Zapisano w Obserwowanych'
        : save.isError
          ? 'Nie udało się, spróbuj ponownie'
          : unsavable.length
            ? `Nie da się zapisać z filtrem: ${unsavable.join(', ')}`
            : 'Zapisz wyszukiwanie'}
    </Button>
  );

  return (
    <Sheet open={sheetOpen} onOpenChange={setSheetOpen}>
      <div className={cn('lg:grid lg:items-start lg:gap-8', panelOpen ? 'lg:grid-cols-[300px_minmax(0,1fr)]' : 'lg:grid-cols-1')}>
        {panelOpen && (
          <aside className="sticky top-6 hidden max-h-[calc(100dvh-3rem)] overflow-y-auto rounded-2xl border border-border bg-card p-4 [scrollbar-width:thin] lg:block">
            <FiltersPanel filters={filters} options={options.data} onApply={update} />
          </aside>
        )}

        <section aria-label="Wyniki" className="min-w-0">
          {/* Telefon: pasek wyszukiwania i szybkie filtry */}
          <div className="lg:hidden">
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
              <SortSelect value={filters.sort} onChange={(sort) => patch({ sort })} className="shrink-0" />
              <Chip onClick={() => setSheetOpen(true)} selected={active > 0}>
                <SlidersHorizontal className="size-3.5" aria-hidden="true" />
                Filtry{active > 0 && ` (${active})`}
              </Chip>
              <Chip selected={filters.dealMin === 62} onClick={() => patch({ dealMin: filters.dealMin === 62 ? undefined : 62 })}>
                Tylko okazje
              </Chip>
              <Chip
                selected={hasAI}
                onClick={() => patch({ meals: hasAI ? filters.meals.filter((m) => m !== 'all_inclusive') : [...filters.meals, 'all_inclusive'] })}
              >
                All Inclusive
              </Chip>
              <Chip selected={filters.starsMin === 4} onClick={() => patch({ starsMin: filters.starsMin === 4 ? undefined : 4 })}>
                4★ i więcej
              </Chip>
              <Chip selected={filters.ratingMin === 8} onClick={() => patch({ ratingMin: filters.ratingMin === 8 ? undefined : 8 })}>
                Ocena 8+
              </Chip>
            </div>

            <div className="flex items-center justify-between pb-1.5">
              <span className="text-sm font-semibold" aria-live="polite">
                {offers.isPending ? 'Szukam…' : `${total.toLocaleString('pl-PL')} ${offerWord(total)}`}
              </span>
              {saveButton}
            </div>
          </div>

          {/* Komputer: pasek narzędzi nad wynikami */}
          <div className="hidden flex-col gap-3 pb-4 lg:flex">
            <div className="flex flex-wrap items-center gap-3">
              <Button
                variant="outline"
                size="sm"
                onClick={() => setPrefs({ desktopFiltersOpen: !panelOpen })}
                aria-pressed={panelOpen}
                title={panelOpen ? 'Ukryj filtry' : 'Pokaż filtry'}
              >
                {panelOpen ? <PanelLeftClose aria-hidden="true" /> : <PanelLeftOpen aria-hidden="true" />}
                {panelOpen ? 'Ukryj filtry' : `Filtry${active ? ` (${active})` : ''}`}
              </Button>
              <h2 className="text-lg font-bold" aria-live="polite">
                {offers.isPending ? 'Szukam…' : `${total.toLocaleString('pl-PL')} ${offerWord(total)}`}
              </h2>
              <span className="text-sm text-muted-foreground">{summary.where}</span>
              <div className="ml-auto flex items-center gap-2">
                {saveButton}
                <SortSelect value={filters.sort} onChange={(sort) => patch({ sort })} />
                <div role="radiogroup" aria-label="Widok wyników" className="flex rounded-full border border-input bg-card p-0.5">
                  {[
                    { v: 'grid' as const, icon: LayoutGrid, label: 'Siatka' },
                    { v: 'list' as const, icon: List, label: 'Lista' },
                  ].map(({ v, icon: Icon, label }) => (
                    <button
                      key={v}
                      type="button"
                      role="radio"
                      aria-checked={prefs.resultsView === v}
                      title={label}
                      onClick={() => setPrefs({ resultsView: v })}
                      className={cn(
                        'flex size-8 items-center justify-center rounded-full text-muted-foreground',
                        prefs.resultsView === v && 'bg-foreground text-background',
                      )}
                    >
                      <Icon className="size-4" aria-hidden="true" />
                      <span className="sr-only">{label}</span>
                    </button>
                  ))}
                </div>
              </div>
            </div>
            {tags.length > 0 && (
              <div className="flex flex-wrap gap-1.5">
                {tags.map((t) => (
                  <button
                    key={t.label}
                    type="button"
                    onClick={() => patch(t.clear)}
                    className="inline-flex h-7 items-center gap-1 rounded-full bg-secondary px-2.5 text-xs font-medium hover:bg-secondary/70"
                  >
                    {t.label}
                    <X className="size-3" aria-label="usuń" />
                  </button>
                ))}
              </div>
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
            <>
              <div className="flex flex-col gap-3 lg:hidden">
                <OfferListCardSkeleton featured />
                <OfferListCardSkeleton />
              </div>
              <div className={cn('hidden gap-4 lg:grid', grid ? 'grid-cols-2 xl:grid-cols-3' : 'grid-cols-1')}>
                {Array.from({ length: 6 }, (_, i) => (
                  <OfferListCardSkeleton key={i} grid={grid} />
                ))}
              </div>
            </>
          ) : list.length === 0 ? (
            <div className="rounded-2xl border border-dashed border-input bg-card p-5 text-sm text-muted-foreground">
              Brak ofert dla tych filtrów. Spróbuj poszerzyć termin albo usunąć część filtrów.
            </div>
          ) : (
            <>
              <ul className="flex flex-col gap-3 lg:hidden">
                {list.map((offer, i) => (
                  <li key={offer.id}>
                    <OfferListCard offer={offer} variant={i === 0 ? 'featured' : 'compact'} />
                  </li>
                ))}
              </ul>
              <ul
                className={cn(
                  'hidden gap-4 lg:grid',
                  grid ? (panelOpen ? 'grid-cols-2 xl:grid-cols-3' : 'grid-cols-3 2xl:grid-cols-4') : 'grid-cols-1 xl:grid-cols-2',
                )}
              >
                {list.map((offer) => (
                  <li key={offer.id}>
                    <OfferListCard offer={offer} variant={grid ? 'grid' : 'compact'} />
                  </li>
                ))}
              </ul>
            </>
          )}

          {offers.hasNextPage && (
            <Button variant="outline" className="mt-4 w-full lg:mx-auto lg:flex lg:w-auto lg:min-w-64" onClick={() => offers.fetchNextPage()} disabled={offers.isFetchingNextPage}>
              {offers.isFetchingNextPage ? 'Ładuję…' : `Pokaż więcej (${(total - list.length).toLocaleString('pl-PL')})`}
            </Button>
          )}
        </section>
      </div>

      {sheetOpen && <FiltersSheet filters={filters} options={options.data} onApply={update} />}
    </Sheet>
  );
}
