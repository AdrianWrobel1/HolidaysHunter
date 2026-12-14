'use client';

import { keepPreviousData, useQuery } from '@tanstack/react-query';
import { Globe2, Loader2, Minus, Plus, SlidersHorizontal, Sparkles } from 'lucide-react';
import { useTheme } from 'next-themes';
import dynamic from 'next/dynamic';
import { usePathname, useRouter, useSearchParams } from 'next/navigation';
import { useCallback, useEffect, useMemo, useRef, useState, useSyncExternalStore } from 'react';

import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet';
import { fetchFilterOptions, fetchMapDestinations, fetchMapFlights, fetchMapRegion, fetchPreferences } from '@/lib/api';
import {
  mapApiParams,
  NIGHTS,
  parseMapFilters,
  PL_AIRPORTS,
  regionApiParams,
  serializeMapFilters,
  whenLabel,
  whenRange,
  type MapCountry,
  type MapFilters,
  type MapFlight,
  type MapHotel,
  type MapRegion,
} from '@/lib/dealMap';
import { formatPrice } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { DealMapHandle, ViewInfo } from './DealMap';
import {
  activeFilterCount,
  FilterControls,
  FlightCard,
  Legend,
  ModeToggle,
  MonthChips,
  PlaceRow,
  placeKey,
  RegionDetail,
  type Place,
} from './MapPanels';

// MapLibre potrzebuje przeglądarki (WebGL) – bez renderowania na serwerze.
const DealMap = dynamic(() => import('./DealMap').then((m) => m.DealMap), { ssr: false });

function useMedia(query: string) {
  return useSyncExternalStore(
    (cb) => {
      const mq = window.matchMedia(query);
      mq.addEventListener('change', cb);
      return () => mq.removeEventListener('change', cb);
    },
    () => window.matchMedia(query).matches,
    () => false,
  );
}

type SheetState = 'peek' | 'half' | 'full';
const PANEL_W = 400;

export function MapScreen() {
  const router = useRouter();
  const pathname = usePathname();
  const sp = useSearchParams();
  const filters = useMemo(() => parseMapFilters(new URLSearchParams(sp.toString())), [sp]);
  const desktop = useMedia('(min-width: 1024px)');
  const { resolvedTheme } = useTheme();
  const theme = resolvedTheme === 'dark' ? 'dark' : 'light';
  const mapRef = useRef<DealMapHandle>(null);

  const [selectedCountry, setSelectedCountry] = useState<string | null>(null);
  const [region, setRegion] = useState<MapRegion | null>(null);
  const [flight, setFlight] = useState<MapFlight | null>(null);
  const [hover, setHover] = useState<string | null>(null);
  const [view, setView] = useState<ViewInfo | null>(null);
  const [filtersOpen, setFiltersOpen] = useState(false);
  const [sheet, setSheet] = useState<SheetState>('peek');

  const set = useCallback(
    (patch: Partial<MapFilters>) => {
      const next = serializeMapFilters({ ...filters, ...patch });
      router.replace(next ? `${pathname}?${next}` : pathname, { scroll: false });
    },
    [filters, pathname, router],
  );

  const prefs = useQuery({ queryKey: ['preferences'], queryFn: fetchPreferences, staleTime: 5 * 60_000 });
  const options = useQuery({ queryKey: ['filter-options'], queryFn: fetchFilterOptions, staleTime: 10 * 60_000 });

  // Pierwsze wejście bez filtrów: wyloty z lotnisk z profilu.
  const seeded = useRef(false);
  const [ready, setReady] = useState(false);
  useEffect(() => {
    if (seeded.current || !(prefs.isFetched || prefs.isError)) return;
    seeded.current = true;
    const home = prefs.data?.home_airports ?? [];
    if (!sp.toString() && home.length) set({ airports: home });
    setReady(true);
  }, [prefs.data, prefs.isFetched, prefs.isError, sp, set]);

  const apiParams = useMemo(() => mapApiParams(filters), [filters]);
  const q = useQuery({
    queryKey: ['map', apiParams.toString()],
    queryFn: () => fetchMapDestinations(apiParams),
    placeholderData: keepPreviousData,
    enabled: ready,
  });
  const data = q.data;

  const flightParams = useMemo(() => {
    const p = new URLSearchParams();
    const { from, to } = whenRange(filters.when);
    if (from) p.set('date_from', from);
    if (to) p.set('date_to', to);
    if (filters.nights) {
      p.set('nights_min', String(NIGHTS[filters.nights].min));
      p.set('nights_max', String(NIGHTS[filters.nights].max));
    }
    // „Wszystkie” lotniska to naprawdę wszystkie, nie tylko te z profilu
    p.set('origins', filters.airports.length ? filters.airports.join(',') : 'all');
    if (filters.budget) p.set('max_price', String(filters.budget));
    return p;
  }, [filters]);
  const fq = useQuery({
    queryKey: ['map-flights', flightParams.toString()],
    queryFn: () => fetchMapFlights(flightParams),
    enabled: filters.flights,
    placeholderData: keepPreviousData,
  });
  const flights = filters.flights ? fq.data?.items : undefined;

  // Region po zmianie filtrów: weź świeże liczby, jeśli nadal jest na mapie.
  const regionLive = region ? (data?.regions.find((r) => r.id === region.id) ?? region) : null;

  // Hotele wybranego miejsca (to samo zapytanie co w panelu – wspólna pamięć podręczna).
  const regionParams = useMemo(() => (regionLive ? regionApiParams(filters, regionLive) : null), [filters, regionLive]);
  const rq = useQuery({
    queryKey: ['map-region', regionParams?.toString() ?? ''],
    queryFn: () => fetchMapRegion(regionParams as URLSearchParams),
    enabled: !!regionParams,
  });
  const hotels = regionLive ? rq.data?.hotels : undefined;
  const openHotel = useCallback((h: MapHotel) => router.push(`/oferta/${h.id}`), [router]);

  const places: Place[] = useMemo(() => {
    if (!data) return [];
    const byMode = (a: Place, b: Place) =>
      filters.mode === 'cena' ? a.min_pp - b.min_pp : (b.best_score ?? -1) - (a.best_score ?? -1) || a.min_pp - b.min_pp;
    if (selectedCountry) {
      return data.regions
        .filter((r) => r.country === selectedCountry)
        .map((r) => ({ kind: 'region' as const, ...r }))
        .sort(byMode);
    }
    if (view?.level === 'region') {
      const [w, s, e, n] = view.bounds;
      return data.regions
        .filter((r) => r.lat !== null && r.lon !== null && r.lon >= w && r.lon <= e && r.lat >= s && r.lat <= n)
        .map((r) => ({ kind: 'region' as const, ...r }))
        .sort(byMode);
    }
    return data.countries.map((c) => ({ kind: 'country' as const, ...c })).sort(byMode);
  }, [data, filters.mode, selectedCountry, view]);

  const selectCountry = useCallback((c: MapCountry) => {
    setRegion(null);
    setFlight(null);
    setSelectedCountry(c.name);
    mapRef.current?.flyToCountry(c);
    setSheet((s) => (s === 'peek' ? 'half' : s));
  }, []);
  const selectRegion = useCallback((r: MapRegion) => {
    setFlight(null);
    setRegion(r);
    setSelectedCountry(r.country);
    mapRef.current?.flyToRegion(r);
    setSheet('half');
  }, []);
  const selectFlight = useCallback((f: MapFlight) => {
    setRegion(null);
    setFlight(f);
    setSheet((s) => (s === 'peek' ? 'half' : s));
  }, []);
  const backToList = () => {
    setRegion(null);
    setFlight(null);
  };
  const showWorld = () => {
    setRegion(null);
    setFlight(null);
    setSelectedCountry(null);
    mapRef.current?.resetView();
    setSheet('peek');
  };
  const surprise = () => {
    if (!data?.regions.length) return;
    const pool = [...data.regions]
      .filter((r) => r.lat !== null)
      .sort((a, b) =>
        filters.mode === 'cena' ? a.min_pp - b.min_pp : (b.best_score ?? -1) - (a.best_score ?? -1) || a.min_pp - b.min_pp,
      )
      .slice(0, 6)
      .filter((r) => r.id !== region?.id);
    if (pool.length) selectRegion(pool[Math.floor(Math.random() * pool.length)]);
  };

  // Łuk "skąd lecisz": z lotniska najlepszej oferty (albo pierwszego z profilu) do miejsca.
  const arc = useMemo(() => {
    const to = regionLive ?? (flight ? { lon: flight.lon, lat: flight.lat, best: null, cheapest: null } : null);
    if (!to || to.lon === null || to.lat === null) return null;
    const airport =
      (regionLive && (regionLive.best?.departure_airport || regionLive.cheapest.departure_airport)) ||
      filters.airports[0] ||
      prefs.data?.home_airports[0] ||
      'Warszawa';
    const from = PL_AIRPORTS[airport] ?? PL_AIRPORTS.Warszawa;
    return { from, to: [to.lon, to.lat] as [number, number] };
  }, [regionLive, flight, filters.airports, prefs.data]);

  const airports = useMemo(() => {
    const all = Object.keys(options.data?.departure_airports ?? {});
    const home = prefs.data?.home_airports ?? [];
    return [...home, ...all.filter((a) => !home.includes(a)).sort((a, b) => a.localeCompare(b, 'pl'))];
  }, [options.data, prefs.data]);

  const padding = useMemo(
    () => (desktop ? { left: PANEL_W + 24, right: 0, top: 0, bottom: 0 } : { left: 0, right: 0, top: 110, bottom: 150 }),
    [desktop],
  );

  const selectedPin = regionLive ? `r:${regionLive.id}` : flight ? `f:${flight.destination}` : selectedCountry ? `c:${selectedCountry}` : null;
  const pricesForLegend = (view?.level === 'region' ? data?.regions : data?.countries)?.map((d) => d.min_pp) ?? [];
  const nFilters = activeFilterCount(filters);

  const listTitle = selectedCountry
    ? `${selectedCountry}: ${places.length} ${places.length === 1 ? 'miejsce' : 'miejsc'}`
    : view?.level === 'region'
      ? `W tym widoku: ${places.length}`
      : filters.mode === 'cena'
        ? 'Najtańsze kierunki'
        : 'Najlepsze okazje';

  const summary = data ? (
    <p className="text-xs text-muted-foreground">
      {data.total_hotels} hoteli · {data.countries.length} krajów · {whenLabel(filters.when).toLowerCase()}
      {data.party.label ? ` · ${data.party.label}` : ''}
    </p>
  ) : null;

  const list = (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between gap-2 px-1">
        <h2 className="text-sm font-semibold">{listTitle}</h2>
        {(selectedCountry || view?.level === 'region') && (
          <button type="button" onClick={showWorld} className="inline-flex items-center gap-1 text-xs font-semibold text-primary hover:underline">
            <Globe2 className="size-3.5" aria-hidden="true" /> Cały świat
          </button>
        )}
      </div>
      {q.isLoading && (
        <ul className="flex flex-col gap-1.5">
          {[0, 1, 2, 3, 4].map((i) => (
            <li key={i} className="h-14 animate-pulse rounded-xl bg-secondary" />
          ))}
        </ul>
      )}
      {q.isError && (
        <p className="rounded-xl bg-secondary p-3 text-sm text-destructive">Nie udało się pobrać mapy. {(q.error as Error).message}</p>
      )}
      {data && places.length === 0 && (
        <div className="rounded-xl bg-secondary p-4 text-sm">
          <p className="font-semibold">Nic tu nie ma dla tych filtrów.</p>
          <p className="mt-1 text-muted-foreground">
            {view?.level === 'region' ? 'Oddal mapę albo ' : ''}poluzuj budżet, termin lub lotniska.
          </p>
        </div>
      )}
      <ol className="flex flex-col">
        {places.map((p, i) => (
          <PlaceRow
            key={placeKey(p)}
            place={p}
            rank={i + 1}
            active={hover === placeKey(p)}
            onHover={(on) => setHover(on ? placeKey(p) : null)}
            onSelect={() => (p.kind === 'country' ? selectCountry(p) : selectRegion(p))}
          />
        ))}
      </ol>
    </div>
  );

  const detail = regionLive ? (
    <RegionDetail key={regionLive.id} region={regionLive} filters={filters} set={set} onBack={backToList} />
  ) : flight ? (
    <FlightCard flight={flight} onClose={backToList} />
  ) : null;

  const loadingPill = q.isFetching && (
    <div className="pointer-events-none absolute left-1/2 top-3 z-20 flex -translate-x-1/2 items-center gap-2 rounded-full bg-card/95 px-3 py-1.5 text-xs font-semibold shadow-md lg:top-5">
      <Loader2 className="size-3.5 animate-spin" aria-hidden="true" /> Liczę ceny…
    </div>
  );

  const zoomButtons = (
    <div className="flex flex-col overflow-hidden rounded-xl border border-border bg-card shadow-sm">
      <button type="button" aria-label="Przybliż" onClick={() => mapRef.current?.zoomBy(1)} className="flex size-10 items-center justify-center hover:bg-secondary">
        <Plus className="size-4" aria-hidden="true" />
      </button>
      <button
        type="button"
        aria-label="Oddal"
        onClick={() => mapRef.current?.zoomBy(-1)}
        className="flex size-10 items-center justify-center border-t border-border hover:bg-secondary"
      >
        <Minus className="size-4" aria-hidden="true" />
      </button>
      <button
        type="button"
        aria-label="Pokaż cały świat"
        onClick={showWorld}
        className="flex size-10 items-center justify-center border-t border-border hover:bg-secondary"
      >
        <Globe2 className="size-4" aria-hidden="true" />
      </button>
    </div>
  );

  const surpriseButton = (
    <button
      type="button"
      onClick={surprise}
      disabled={!data?.regions.length}
      className="inline-flex h-10 items-center gap-1.5 rounded-full bg-foreground px-4 text-sm font-semibold text-background shadow-md transition-transform hover:scale-[1.03] disabled:opacity-50"
    >
      <Sparkles className="size-4" aria-hidden="true" /> Zaskocz mnie
    </button>
  );

  // --- komputer --------------------------------------------------------------------------------
  if (desktop) {
    return (
      <div className="relative h-dvh overflow-hidden bg-background">
        <DealMap
          handle={mapRef}
          data={data}
          flights={flights}
          hotels={hotels}
          onSelectHotel={openHotel}
          mode={filters.mode}
          theme={theme}
          selectedId={selectedPin}
          selectedCountry={selectedCountry}
          hoverId={hover}
          arc={arc}
          padding={padding}
          onSelectCountry={selectCountry}
          onSelectRegion={selectRegion}
          onSelectFlight={selectFlight}
          onHover={setHover}
          onView={setView}
        />
        {loadingPill}
        <aside
          className="absolute bottom-4 left-4 top-4 z-10 flex flex-col overflow-hidden rounded-2xl border border-border bg-card/97 shadow-xl backdrop-blur"
          style={{ width: PANEL_W }}
          aria-label="Mapa okazji – lista i filtry"
        >
          <div className="flex flex-col gap-3 border-b border-border p-4">
            <div className="flex items-center justify-between gap-2">
              <div>
                <h1 className="text-xl font-bold tracking-tight">Mapa okazji</h1>
                {summary}
              </div>
              <ModeToggle mode={filters.mode} onChange={(mode) => set({ mode })} />
            </div>
            <MonthChips value={filters.when} onChange={(when) => set({ when })} />
            <button
              type="button"
              onClick={() => setFiltersOpen((o) => !o)}
              aria-expanded={filtersOpen}
              className="inline-flex items-center gap-1.5 self-start text-sm font-semibold text-primary hover:underline"
            >
              <SlidersHorizontal className="size-4" aria-hidden="true" />
              {filtersOpen ? 'Ukryj filtry' : `Filtry${nFilters ? ` (${nFilters})` : ''}`}
            </button>
            {filtersOpen && (
              <div className="max-h-[45vh] overflow-y-auto pr-1">
                <FilterControls filters={filters} set={set} airports={airports} partyLabel={data?.party.label ?? null} />
              </div>
            )}
          </div>
          <div className="min-h-0 flex-1 overflow-y-auto p-3">{detail ?? list}</div>
        </aside>
        <div className="absolute right-4 top-4 z-10 flex items-center gap-2">{surpriseButton}</div>
        <div className="absolute bottom-8 right-4 z-10 flex flex-col items-end gap-2">
          <Legend mode={filters.mode} prices={pricesForLegend} />
          {zoomButtons}
        </div>
      </div>
    );
  }

  // --- telefon ---------------------------------------------------------------------------------
  return (
    <div className="relative h-[calc(100dvh-4rem-env(safe-area-inset-bottom))] overflow-hidden bg-background">
      <DealMap
        handle={mapRef}
        data={data}
        flights={flights}
        hotels={hotels}
        onSelectHotel={openHotel}
        mode={filters.mode}
        theme={theme}
        selectedId={selectedPin}
        selectedCountry={selectedCountry}
        hoverId={hover}
        arc={arc}
        padding={padding}
        compact
        onSelectCountry={selectCountry}
        onSelectRegion={selectRegion}
        onSelectFlight={selectFlight}
        onView={setView}
      />
      <div className="absolute inset-x-0 top-0 z-10 flex flex-col gap-2 bg-gradient-to-b from-background via-background/80 to-transparent px-3 pb-4 pt-[max(0.75rem,env(safe-area-inset-top))]">
        <div className="flex items-center gap-2">
          <h1 className="sr-only">Mapa okazji</h1>
          <ModeToggle mode={filters.mode} onChange={(mode) => set({ mode })} className="shadow-sm" />
          <div className="flex-1" />
          <button
            type="button"
            onClick={surprise}
            aria-label="Zaskocz mnie"
            className="flex size-10 items-center justify-center rounded-full bg-foreground text-background shadow-md"
          >
            <Sparkles className="size-4" aria-hidden="true" />
          </button>
          <button
            type="button"
            onClick={() => setFiltersOpen(true)}
            className="relative inline-flex h-10 items-center gap-1.5 rounded-full border border-input bg-card px-3.5 text-sm font-semibold shadow-sm"
          >
            <SlidersHorizontal className="size-4" aria-hidden="true" /> Filtry
            {nFilters > 0 && (
              <span className="absolute -right-1 -top-1 flex size-5 items-center justify-center rounded-full bg-primary text-[11px] font-bold text-primary-foreground">
                {nFilters}
              </span>
            )}
          </button>
        </div>
        <MonthChips value={filters.when} onChange={(when) => set({ when })} />
      </div>
      {loadingPill}
      <div className={cn('absolute right-3 z-10 transition-all', sheet === 'peek' ? 'bottom-[164px]' : 'hidden')}>{zoomButtons}</div>

      <MobileSheet state={sheet} setState={setSheet}>
        {detail ?? (
          <>
            {data && (
              <div className="mb-2 px-1">
                <p className="text-sm font-semibold">
                  {places.length ? (
                    <>
                      {places.length} {places.length === 1 ? 'kierunek' : places.length < 5 ? 'kierunki' : 'kierunków'} · od{' '}
                      {formatPrice(Math.min(...places.map((p) => p.min_pp)))}
                    </>
                  ) : (
                    'Brak ofert dla tych filtrów'
                  )}
                </p>
                {summary}
              </div>
            )}
            {list}
            <Legend mode={filters.mode} prices={pricesForLegend} className="mt-3" />
          </>
        )}
      </MobileSheet>

      <Sheet open={filtersOpen} onOpenChange={setFiltersOpen}>
        <SheetContent>
          <div className="border-b border-border px-5 pb-3 pt-5">
            <SheetTitle>Filtry mapy</SheetTitle>
            <SheetDescription>Kolor pinezek liczy się z ofert, które zostają po filtrach.</SheetDescription>
          </div>
          <div className="overflow-y-auto px-5 py-4">
            <FilterControls filters={filters} set={set} airports={airports} partyLabel={data?.party.label ?? null} />
          </div>
          <div className="border-t border-border p-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
            <button
              type="button"
              onClick={() => setFiltersOpen(false)}
              className="h-11 w-full rounded-lg bg-primary text-sm font-semibold text-primary-foreground"
            >
              Pokaż {data ? `${data.total_hotels} hoteli` : 'mapę'}
            </button>
          </div>
        </SheetContent>
      </Sheet>
    </div>
  );
}

/** Panel od dołu z trzema wysokościami; przeciągnij uchwyt albo stuknij, żeby zmienić. */
function MobileSheet({ state, setState, children }: { state: SheetState; setState: (s: SheetState) => void; children: React.ReactNode }) {
  const start = useRef<number | null>(null);
  const swiped = useRef(false);
  const order: SheetState[] = ['peek', 'half', 'full'];
  const move = (dir: 1 | -1) => setState(order[Math.max(0, Math.min(2, order.indexOf(state) + dir))]);
  const height = state === 'peek' ? 'h-[150px]' : state === 'half' ? 'h-[55%]' : 'h-[calc(100%-1rem)]';
  return (
    <section
      aria-label="Lista kierunków"
      className={cn(
        'absolute inset-x-0 bottom-0 z-20 flex flex-col rounded-t-3xl border-t border-border bg-card shadow-[0_-8px_30px_-12px_rgb(0_0_0/0.35)] transition-[height] duration-300 ease-out',
        height,
      )}
    >
      <button
        type="button"
        aria-label={state === 'full' ? 'Zwiń listę' : 'Rozwiń listę'}
        onClick={() => {
          if (swiped.current) {
            swiped.current = false;
            return;
          }
          setState(state === 'full' ? 'peek' : state === 'peek' ? 'half' : 'full');
        }}
        onPointerDown={(e) => {
          start.current = e.clientY;
        }}
        onPointerUp={(e) => {
          if (start.current === null) return;
          const dy = e.clientY - start.current;
          start.current = null;
          swiped.current = Math.abs(dy) > 24;
          if (swiped.current) move(dy < 0 ? 1 : -1);
        }}
        className="flex h-7 w-full shrink-0 touch-none items-center justify-center"
      >
        <span className="h-1.5 w-10 rounded-full bg-muted-foreground/40" />
      </button>
      <div className={cn('min-h-0 flex-1 px-3 pb-3', state === 'peek' ? 'overflow-hidden' : 'overflow-y-auto')}>{children}</div>
    </section>
  );
}
