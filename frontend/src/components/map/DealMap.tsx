'use client';

import 'maplibre-gl/dist/maplibre-gl.css';

import maplibregl, { type GeoJSONSource, type StyleSpecification } from 'maplibre-gl';
import { useEffect, useImperativeHandle, useLayoutEffect, useMemo, useRef, type RefObject } from 'react';

import {
  compactPrice,
  dealSwatch,
  greatCircle,
  priceBreaks,
  priceSwatch,
  type MapCountry,
  type MapFlight,
  type MapHotel,
  type MapMode,
  type MapRegion,
  type MapResponse,
  type Swatch,
} from '@/lib/dealMap';

/** Poniżej tego przybliżenia pokazujemy kraje, powyżej regiony (kurorty). */
export const REGION_ZOOM = 4;

const OFM = 'https://tiles.openfreemap.org';

const THEMES = {
  light: {
    ocean: '#dbe7ec',
    land: '#f7f5f2',
    border: '#d3cdc6',
    water: '#dbe7ec',
    label: '#57534e',
    halo: '#f7f5f2',
    road: '#e7e1da',
    fillOpacity: 0.5,
    sky: '#c9dbe4',
    arc: '#0f766e',
  },
  dark: {
    ocean: '#0d1417',
    land: '#24201e',
    border: '#3d3734',
    water: '#0d1417',
    label: '#a8a29e',
    halo: '#24201e',
    road: '#332d2a',
    fillOpacity: 0.38,
    sky: '#0b1a22',
    arc: '#2dd4bf',
  },
} as const;
type ThemeName = keyof typeof THEMES;

function buildStyle(theme: ThemeName): StyleSpecification {
  const t = THEMES[theme];
  return {
    version: 8,
    projection: { type: 'globe' },
    glyphs: `${OFM}/fonts/{fontstack}/{range}.pbf`,
    sky: {
      'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 0.9, 4, 0.6, 6, 0],
      'sky-color': t.sky,
      'horizon-color': t.sky,
    },
    sources: {
      countries: { type: 'geojson', data: '/map/countries.geojson', promoteId: 'iso' },
      // Szczegóły (wybrzeże, miasta, drogi) z darmowego OpenFreeMap; bez internetu mapa działa na samych krajach.
      ofm: { type: 'vector', url: `${OFM}/planet` },
      arc: { type: 'geojson', data: { type: 'FeatureCollection', features: [] } },
    },
    layers: [
      { id: 'ocean', type: 'background', paint: { 'background-color': t.ocean } },
      { id: 'land', type: 'fill', source: 'countries', paint: { 'fill-color': t.land } },
      {
        id: 'choropleth',
        type: 'fill',
        source: 'countries',
        paint: {
          'fill-color': ['coalesce', ['feature-state', 'color'], t.land],
          // po przybliżeniu kolor kraju tylko lekko podbarwia ląd, żeby nie przykrywał szczegółów
          'fill-opacity': [
            'interpolate',
            ['linear'],
            ['zoom'],
            3,
            [
              'case',
              ['boolean', ['feature-state', 'hover'], false],
              Math.min(0.85, t.fillOpacity + 0.25),
              ['boolean', ['feature-state', 'has'], false],
              t.fillOpacity,
              0,
            ],
            6,
            ['case', ['boolean', ['feature-state', 'has'], false], 0.14, 0],
          ],
          'fill-opacity-transition': { duration: 250 },
        },
      },
      {
        id: 'ofm-water',
        type: 'fill',
        source: 'ofm',
        'source-layer': 'water',
        minzoom: 4.5,
        paint: { 'fill-color': t.water },
      },
      {
        id: 'ofm-roads',
        type: 'line',
        source: 'ofm',
        'source-layer': 'transportation',
        minzoom: 6,
        filter: ['in', ['get', 'class'], ['literal', ['motorway', 'trunk', 'primary']]],
        paint: { 'line-color': t.road, 'line-width': ['interpolate', ['linear'], ['zoom'], 6, 0.5, 10, 1.6] },
      },
      {
        id: 'borders',
        type: 'line',
        source: 'countries',
        paint: { 'line-color': t.border, 'line-width': ['interpolate', ['linear'], ['zoom'], 1, 0.4, 6, 1.2] },
      },
      {
        id: 'country-selected',
        type: 'line',
        source: 'countries',
        filter: ['==', ['get', 'iso'], ''],
        paint: { 'line-color': t.arc, 'line-width': 2 },
      },
      {
        id: 'arc',
        type: 'line',
        source: 'arc',
        filter: ['==', ['geometry-type'], 'LineString'],
        layout: { 'line-cap': 'round' },
        paint: { 'line-color': t.arc, 'line-width': 2.2, 'line-dasharray': [1.5, 1.5], 'line-opacity': 0.9 },
      },
      {
        id: 'arc-origin',
        type: 'circle',
        source: 'arc',
        filter: ['==', ['geometry-type'], 'Point'],
        paint: {
          'circle-radius': 5,
          'circle-color': t.arc,
          'circle-stroke-color': t.halo,
          'circle-stroke-width': 2,
        },
      },
      {
        id: 'ofm-places',
        type: 'symbol',
        source: 'ofm',
        'source-layer': 'place',
        minzoom: 5,
        filter: ['in', ['get', 'class'], ['literal', ['city', 'town']]],
        layout: {
          'text-field': ['coalesce', ['get', 'name:pl'], ['get', 'name']],
          'text-font': ['Noto Sans Regular'],
          'text-size': ['interpolate', ['linear'], ['zoom'], 5, 10, 10, 13],
          'text-padding': 8,
        },
        paint: { 'text-color': t.label, 'text-halo-color': t.halo, 'text-halo-width': 1.4 },
      },
    ],
  };
}

export interface PinItem {
  id: string;
  kind: 'country' | 'region' | 'flight' | 'hotel';
  lng: number;
  lat: number;
  name: string;
  value: string;
  sub?: string;
  swatch: Swatch;
  /** niższa = ważniejsza (pierwsza dostaje miejsce na mapie) */
  priority: number;
  hot: boolean;
}

export interface DealMapHandle {
  flyToCountry: (c: MapCountry) => void;
  flyToRegion: (r: MapRegion) => void;
  resetView: () => void;
  zoomBy: (delta: number) => void;
}

export interface ViewInfo {
  level: 'country' | 'region';
  bounds: [number, number, number, number];
}

interface Props {
  /** Sterowanie kamerą z zewnątrz (next/dynamic nie przekazuje zwykłego ref). */
  handle: RefObject<DealMapHandle | null>;
  data?: MapResponse;
  flights?: MapFlight[];
  /** hotele wybranego miejsca, które mają współrzędne */
  hotels?: MapHotel[];
  mode: MapMode;
  theme: ThemeName;
  selectedId?: string | null;
  selectedCountry?: string | null;
  hoverId?: string | null;
  arc?: { from: [number, number]; to: [number, number] } | null;
  /** miejsce zasłonięte przez panele (px), żeby przybliżenia nie chowały celu pod nimi */
  padding?: { left: number; right: number; top: number; bottom: number };
  compact?: boolean;
  onSelectCountry: (c: MapCountry) => void;
  onSelectRegion: (r: MapRegion) => void;
  onSelectFlight?: (f: MapFlight) => void;
  onSelectHotel?: (h: MapHotel) => void;
  onHover?: (id: string | null) => void;
  onView?: (v: ViewInfo) => void;
}

/** fitBounds, który nie wysypuje strony, gdy obszar nie mieści się w oknie. */
function fit(map: maplibregl.Map, bounds: maplibregl.LngLatBoundsLike, options: maplibregl.FitBoundsOptions) {
  try {
    // fitBounds dolicza margines zapamiętany w mapie – zostaje tylko ten podany tutaj
    map.setPadding({ left: 0, right: 0, top: 0, bottom: 0 });
    map.fitBounds(bounds, options);
  } catch (e) {
    console.warn('[mapa] fitBounds', e);
  }
}

function escapeHtml(s: string) {
  return s.replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c]!);
}

const FLAME =
  '<svg viewBox="0 0 24 24" width="12" height="12" fill="currentColor" aria-hidden="true"><path d="M12 2c1 3.5 5 6 5 11a5 5 0 0 1-10 0c0-2 1-3.5 2-4.5 0 2 1 3 2 3 0-3-1-6 1-9.5Z"/></svg>';
const PLANE =
  '<svg viewBox="0 0 24 24" width="12" height="12" fill="currentColor" aria-hidden="true"><path d="M21 16v-2l-8-5V3.5a1.5 1.5 0 0 0-3 0V9l-8 5v2l8-2.5V19l-2 1.5V22l3.5-1 3.5 1v-1.5L13 19v-5.5Z"/></svg>';

/** Etykiety pinezek dla danego trybu kolorów. */
export function pinsFor(data: MapResponse | undefined, level: 'country' | 'region', mode: MapMode): PinItem[] {
  if (!data) return [];
  const items = (level === 'country' ? data.countries : data.regions).filter((d) => d.lat !== null && d.lon !== null);
  const breaks = priceBreaks(items.map((d) => d.min_pp));
  return items.map((d) => {
    const id = level === 'country' ? `c:${(d as MapCountry).name}` : `r:${(d as MapRegion).id}`;
    const discount = d.best?.discount_pct ?? d.best_discount_pct;
    const dealValue =
      d.best_score === null
        ? compactPrice(d.min_pp)
        : discount !== null && discount !== undefined && discount >= 1
          ? `−${Math.round(discount)}%`
          : compactPrice(d.min_pp);
    const swatch = mode === 'cena' ? priceSwatch(d.min_pp, breaks) : dealSwatch(d.best_score);
    return {
      id,
      kind: level,
      lng: d.lon as number,
      lat: d.lat as number,
      name: level === 'country' ? (d as MapCountry).name : (d as MapRegion).name,
      value: mode === 'cena' ? `od ${compactPrice(d.min_pp)}` : dealValue,
      swatch,
      // okazje: najpierw klasa koloru (super/okazja/dobra…), w niej najwięcej ofert
      priority: mode === 'cena' ? d.min_pp : -Math.floor((d.best_score ?? 0) / 10) * 100_000 - d.offers,
      hot: (d.best_score ?? 0) >= 80,
    };
  });
}

function flightPins(flights: MapFlight[]): PinItem[] {
  const breaks = priceBreaks(flights.map((f) => f.price));
  return flights.map((f) => ({
    id: `f:${f.destination}`,
    kind: 'flight' as const,
    lng: f.lon,
    lat: f.lat,
    name: f.destination_name,
    value: compactPrice(f.price),
    swatch: priceSwatch(f.price, breaks),
    priority: 100_000 + f.price,
    hot: false,
  }));
}

function hotelPins(hotels: MapHotel[], mode: MapMode): PinItem[] {
  const placed = hotels.filter((h) => h.lat !== null && h.lon !== null);
  const breaks = priceBreaks(placed.map((h) => h.price_pp));
  return placed.map((h, i) => ({
    id: `h:${h.id}`,
    kind: 'hotel' as const,
    lng: h.lon as number,
    lat: h.lat as number,
    name: h.hotel_name,
    value: mode === 'cena' || !h.discount_pct || h.discount_pct < 1 ? compactPrice(h.price_pp) : `−${Math.round(h.discount_pct)}%`,
    swatch: mode === 'cena' ? priceSwatch(h.price_pp, breaks) : dealSwatch(h.deal_score),
    // hotele nad kurortami: lista jest już posortowana (najlepsza okazja pierwsza)
    priority: -1_000_000 + i,
    hot: (h.deal_score ?? 0) >= 80,
  }));
}

function pinHtml(p: PinItem) {
  const icon = p.kind === 'flight' ? PLANE : p.hot ? FLAME : '';
  return `<span class="hh-pin-dot"></span><span class="hh-pin-body">${icon}<span class="hh-pin-name">${escapeHtml(
    p.name,
  )}</span><span class="hh-pin-value">${escapeHtml(p.value)}</span></span>`;
}

interface PinEntry {
  item: PinItem;
  marker: maplibregl.Marker;
  el: HTMLDivElement;
  w: number;
  h: number;
}

export function DealMap(props: Props) {
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<maplibregl.Map | null>(null);
  const pins = useRef(new Map<string, PinEntry>());
  const levelRef = useRef<'country' | 'region'>('country');
  const propsRef = useRef(props);
  const frame = useRef<number | null>(null);
  const hoverIso = useRef<string | null>(null);
  const loaded = useRef(false);

  const { data, flights, mode, theme, selectedId, hoverId, arc, selectedCountry, padding, compact } = props;

  const isoState = useMemo(() => {
    // kraj (ISO) -> najlepszy kolor; Hiszpania i Wyspy Kanaryjskie to jeden kształt na mapie
    const out = new Map<string, { swatch: Swatch; country: MapCountry }>();
    if (!data) return out;
    const breaks = priceBreaks(data.countries.map((c) => c.min_pp));
    for (const c of data.countries) {
      if (!c.iso2) continue;
      const prev = out.get(c.iso2);
      const better =
        !prev ||
        (mode === 'cena' ? c.min_pp < prev.country.min_pp : (c.best_score ?? -1) > (prev.country.best_score ?? -1));
      if (better) {
        out.set(c.iso2, { swatch: mode === 'cena' ? priceSwatch(c.min_pp, breaks) : dealSwatch(c.best_score), country: c });
      }
    }
    return out;
  }, [data, mode]);
  const isoRef = useRef(isoState);
  // najnowsze propsy dla obsługi zdarzeń MapLibre (rejestrowanej raz, przy tworzeniu mapy)
  useLayoutEffect(() => {
    propsRef.current = props;
    isoRef.current = isoState;
  });

  /** Sam obszar zasłonięty panelami (środek mapy = środek widocznej części). */
  const panelPad = () => {
    const p = propsRef.current.padding ?? { left: 0, right: 0, top: 0, bottom: 0 };
    // telefon: po wyborze miejsca panel od dołu zajmuje ~55% wysokości
    const h = mapRef.current?.getCanvas().clientHeight ?? 0;
    return propsRef.current.compact ? { ...p, bottom: Math.round(h * 0.55) } : p;
  };
  /** Margines kamery: panele zasłaniające mapę + trochę oddechu. */
  const pad = () => {
    const p = propsRef.current.padding ?? { left: 0, right: 0, top: 0, bottom: 0 };
    const b = panelPad().bottom;
    const out = { left: p.left + 40, right: p.right + 40, top: p.top + 60, bottom: Math.max(p.bottom, b) + 30 };
    // na małym ekranie marginesy nie mogą zjeść całej mapy (fitBounds wtedy nic nie robi)
    const c = mapRef.current?.getCanvas();
    if (c) {
      const fx = Math.min(1, (c.clientWidth - 80) / (out.left + out.right || 1));
      const fy = Math.min(1, (c.clientHeight - 80) / (out.top + out.bottom || 1));
      out.left *= fx;
      out.right *= fx;
      out.top *= fy;
      out.bottom *= fy;
    }
    return out;
  };
  const center = (): [number, number] => (propsRef.current.compact ? [22, 36] : [16, 37]);

  // --- rozmieszczenie pinezek bez nakładania się ------------------------------------------------
  const layout = () => {
    const map = mapRef.current;
    if (!map) return;
    const sel = propsRef.current.selectedId;
    const hov = propsRef.current.hoverId;
    const entries = [...pins.current.values()];
    // wybrana, potem wskazana pinezka zawsze przed zwykłym priorytetem
    const rank = (e: PinEntry) => (e.item.id === sel ? 0 : e.item.id === hov ? 1 : 2);
    entries.sort((a, b) => rank(a) - rank(b) || a.item.priority - b.item.priority);
    const placed: [number, number, number, number][] = [];
    const transform = map.transform as unknown as { isLocationOccluded?: (l: maplibregl.LngLat) => boolean };
    const canvas = map.getCanvas();
    const W = canvas.clientWidth;
    const H = canvas.clientHeight;
    entries.forEach((e, i) => {
      const ll = new maplibregl.LngLat(e.item.lng, e.item.lat);
      const pt = map.project(ll);
      const occluded = transform.isLocationOccluded?.(ll) ?? false;
      if (!e.w) {
        // mierz pełną etykietę, nawet gdy pinezka jest teraz kropką
        const wasDot = e.el.classList.contains('is-dot');
        if (wasDot) e.el.classList.remove('is-dot');
        e.w = e.el.offsetWidth || 90;
        e.h = e.el.offsetHeight || 30;
        if (wasDot) e.el.classList.add('is-dot');
      }
      // pinezka stoi nad punktem: prostokąt nad nim, z marginesem
      // lekko węższy prostokąt: zaokrąglone końce pigułek mogą na siebie zachodzić
      const box: [number, number, number, number] = [pt.x - e.w * 0.44, pt.y - e.h - 6, pt.x + e.w * 0.44, pt.y];
      const offscreen = pt.x < -50 || pt.y < -50 || pt.x > W + 50 || pt.y > H + 50;
      const collides = placed.some((b) => box[0] < b[2] && box[2] > b[0] && box[1] < b[3] && box[3] > b[1]);
      const full = !occluded && !offscreen && (!collides || e.item.id === sel);
      if (full) placed.push(box);
      e.el.classList.toggle('is-dot', !full);
      e.el.classList.toggle('is-selected', e.item.id === sel);
      e.el.classList.toggle('is-hover', e.item.id === hov);
      e.el.style.zIndex = String(full ? 1000 - Math.min(i, 999) + (e.item.id === sel ? 2000 : 0) : 0);
    });
  };
  const scheduleLayout = () => {
    if (frame.current !== null) return;
    frame.current = requestAnimationFrame(() => {
      frame.current = null;
      layout();
    });
  };

  const rebuildPins = () => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    const p = propsRef.current;
    const level = levelRef.current;
    const hotelItems = p.hotels ? hotelPins(p.hotels, p.mode) : [];
    const items = [
      // gdy widać hotele wybranego miejsca, jego własna pinezka tylko by je zasłaniała
      ...pinsFor(p.data, level, p.mode).filter((i) => !(hotelItems.length && i.id === p.selectedId)),
      ...(p.flights ? flightPins(p.flights) : []),
      ...hotelItems,
    ];
    const keep = new Set(items.map((i) => i.id));
    for (const [id, e] of pins.current) {
      if (!keep.has(id)) {
        e.marker.remove();
        pins.current.delete(id);
      }
    }
    for (const item of items) {
      let e = pins.current.get(item.id);
      if (!e) {
        const el = document.createElement('div');
        el.className = `hh-pin hh-pin--${item.kind}`;
        el.setAttribute('role', 'button');
        el.tabIndex = 0;
        el.addEventListener('click', (ev) => {
          ev.stopPropagation();
          activate(item.id);
        });
        el.addEventListener('keydown', (ev) => {
          if (ev.key === 'Enter' || ev.key === ' ') {
            ev.preventDefault();
            activate(item.id);
          }
        });
        el.addEventListener('mouseenter', () => propsRef.current.onHover?.(item.id));
        el.addEventListener('mouseleave', () => propsRef.current.onHover?.(null));
        const marker = new maplibregl.Marker({ element: el, anchor: 'bottom', opacityWhenCovered: '0' })
          .setLngLat([item.lng, item.lat])
          .addTo(map);
        e = { item, marker, el, w: 0, h: 0 };
        pins.current.set(item.id, e);
      }
      e.item = item;
      e.el.innerHTML = pinHtml(item);
      e.el.style.setProperty('--pin-bg', item.swatch.bg);
      e.el.style.setProperty('--pin-fg', item.swatch.fg);
      e.el.setAttribute('aria-label', `${item.name}: ${item.value}`);
      e.marker.setLngLat([item.lng, item.lat]);
      e.w = 0;
    }
    scheduleLayout();
  };

  const activate = (id: string) => {
    const p = propsRef.current;
    if (!p.data) return;
    if (id.startsWith('c:')) {
      const c = p.data.countries.find((x) => `c:${x.name}` === id);
      if (c) p.onSelectCountry(c);
    } else if (id.startsWith('r:')) {
      const r = p.data.regions.find((x) => `r:${x.id}` === id);
      if (r) p.onSelectRegion(r);
    } else if (id.startsWith('h:')) {
      const h = p.hotels?.find((x) => `h:${x.id}` === id);
      if (h) p.onSelectHotel?.(h);
    } else if (id.startsWith('f:')) {
      const f = p.flights?.find((x) => `f:${x.destination}` === id);
      if (f) p.onSelectFlight?.(f);
    }
  };

  const reportView = () => {
    const map = mapRef.current;
    if (!map) return;
    const b = map.getBounds();
    propsRef.current.onView?.({
      level: levelRef.current,
      bounds: [b.getWest(), b.getSouth(), b.getEast(), b.getNorth()],
    });
  };

  const applyCountryStates = () => {
    const map = mapRef.current;
    if (!map || !loaded.current || !map.getSource('countries')) return;
    map.removeFeatureState({ source: 'countries' });
    for (const [iso, s] of isoRef.current) {
      map.setFeatureState({ source: 'countries', id: iso }, { has: true, color: s.swatch.bg });
    }
  };

  // --- utworzenie mapy ----------------------------------------------------------------------------
  useEffect(() => {
    if (!container.current) return;
    const map = new maplibregl.Map({
      container: container.current,
      style: buildStyle(propsRef.current.theme),
      center: propsRef.current.compact ? [22, 36] : [16, 37],
      zoom: propsRef.current.compact ? 1.6 : 3,
      minZoom: 1,
      maxZoom: 11,
      attributionControl: { compact: true, customAttribution: 'Natural Earth · OpenFreeMap · © OpenStreetMap' },
      dragRotate: false,
      pitchWithRotate: false,
      renderWorldCopies: false,
    });
    map.touchZoomRotate.disableRotation();
    mapRef.current = map;

    map.on('load', () => {
      loaded.current = true;
      levelRef.current = map.getZoom() >= REGION_ZOOM ? 'region' : 'country';
      applyCountryStates();
      rebuildPins();
      reportView();
    });
    map.on('style.load', () => {
      if (!loaded.current) return;
      applyCountryStates();
    });
    map.on('move', scheduleLayout);
    map.on('moveend', reportView);
    map.on('zoom', () => {
      const level = map.getZoom() >= REGION_ZOOM ? 'region' : 'country';
      if (level !== levelRef.current) {
        levelRef.current = level;
        rebuildPins();
        reportView();
      }
    });
    map.on('mousemove', 'choropleth', (e) => {
      const iso = (e.features?.[0]?.properties?.iso as string | undefined) ?? null;
      const has = iso ? isoRef.current.has(iso) : false;
      map.getCanvas().style.cursor = has ? 'pointer' : '';
      if (hoverIso.current && hoverIso.current !== iso) {
        map.setFeatureState({ source: 'countries', id: hoverIso.current }, { hover: false });
      }
      hoverIso.current = has ? iso : null;
      if (has && iso) map.setFeatureState({ source: 'countries', id: iso }, { hover: true });
    });
    map.on('mouseleave', 'choropleth', () => {
      map.getCanvas().style.cursor = '';
      if (hoverIso.current) map.setFeatureState({ source: 'countries', id: hoverIso.current }, { hover: false });
      hoverIso.current = null;
    });
    map.on('click', 'choropleth', (e) => {
      const iso = e.features?.[0]?.properties?.iso as string | undefined;
      const hit = iso ? isoRef.current.get(iso) : undefined;
      if (hit) propsRef.current.onSelectCountry(hit.country);
    });
    // bez internetu (kafelki OpenFreeMap) mapa ma działać dalej na samych kształtach krajów
    map.on('error', (e) => {
      if (String(e.error?.message || '').includes('openfreemap')) return;
      console.warn('[mapa]', e.error?.message);
    });

    const ro = new ResizeObserver(() => map.resize());
    ro.observe(container.current);
    const pinsMap = pins.current;
    return () => {
      ro.disconnect();
      pinsMap.forEach((e) => e.marker.remove());
      pinsMap.clear();
      map.remove();
      mapRef.current = null;
      loaded.current = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // motyw: podmień kolory warstw bez przeładowania mapy
  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    const t = THEMES[theme];
    map.setPaintProperty('ocean', 'background-color', t.ocean);
    map.setPaintProperty('land', 'fill-color', t.land);
    map.setPaintProperty('choropleth', 'fill-color', ['coalesce', ['feature-state', 'color'], t.land]);
    map.setPaintProperty('ofm-water', 'fill-color', t.water);
    map.setPaintProperty('ofm-roads', 'line-color', t.road);
    map.setPaintProperty('borders', 'line-color', t.border);
    map.setPaintProperty('country-selected', 'line-color', t.arc);
    map.setPaintProperty('arc', 'line-color', t.arc);
    map.setPaintProperty('arc-origin', 'circle-color', t.arc);
    map.setPaintProperty('arc-origin', 'circle-stroke-color', t.halo);
    map.setPaintProperty('ofm-places', 'text-color', t.label);
    map.setPaintProperty('ofm-places', 'text-halo-color', t.halo);
    map.setSky({ 'atmosphere-blend': ['interpolate', ['linear'], ['zoom'], 0, 0.9, 4, 0.6, 6, 0], 'sky-color': t.sky, 'horizon-color': t.sky });
  }, [theme]);

  useEffect(() => {
    applyCountryStates();
    rebuildPins();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [data, mode, flights, isoState, props.hotels]);

  // hotele wybranego miejsca: pokaż je wszystkie
  const hotelKey = (props.hotels ?? [])
    .filter((h) => h.lat !== null && h.lon !== null)
    .map((h) => h.id)
    .join(',');
  useEffect(() => {
    const map = mapRef.current;
    const pts = (propsRef.current.hotels ?? []).filter((h) => h.lat !== null && h.lon !== null);
    if (!map || !pts.length) return;
    const lons = pts.map((h) => h.lon as number);
    const lats = pts.map((h) => h.lat as number);
    fit(map, 
      [
        [Math.min(...lons), Math.min(...lats)],
        [Math.max(...lons), Math.max(...lats)],
      ],
      { padding: pad(), maxZoom: 12, duration: 1000, essential: true },
    );
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [hotelKey]);

  useEffect(() => {
    scheduleLayout();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [selectedId, hoverId]);

  useEffect(() => {
    const map = mapRef.current;
    if (!map || !loaded.current) return;
    const iso = selectedCountry ? data?.countries.find((c) => c.name === selectedCountry)?.iso2 ?? '' : '';
    map.setFilter('country-selected', ['==', ['get', 'iso'], iso]);
  }, [selectedCountry, data]);

  useEffect(() => {
    const map = mapRef.current;
    const apply = () => {
      const src = map?.getSource('arc') as GeoJSONSource | undefined;
      if (!src) return;
      src.setData({
        type: 'FeatureCollection',
        features: arc
          ? [
              { type: 'Feature', properties: {}, geometry: { type: 'LineString', coordinates: greatCircle(arc.from, arc.to) } },
              { type: 'Feature', properties: {}, geometry: { type: 'Point', coordinates: arc.from } },
            ]
          : [],
      });
    };
    if (map && loaded.current) apply();
    else map?.once('load', apply);
  }, [arc]);


  useImperativeHandle(props.handle, () => ({
    flyToCountry: (c) => {
      const map = mapRef.current;
      if (!map) return;
      if (c.bounds && (c.bounds[2] - c.bounds[0] > 0.5 || c.bounds[3] - c.bounds[1] > 0.5)) {
        fit(map, 
          [
            [c.bounds[0], c.bounds[1]],
            [c.bounds[2], c.bounds[3]],
          ],
          { padding: pad(), maxZoom: 6, duration: 1200, essential: true },
        );
        // zawsze wejdź na poziom regionów
        map.once('moveend', () => {
          if (map.getZoom() < REGION_ZOOM + 0.2) map.easeTo({ zoom: REGION_ZOOM + 0.3 });
        });
      } else if (c.lon !== null && c.lat !== null) {
        map.flyTo({ center: [c.lon, c.lat], zoom: 6, padding: panelPad(), duration: 1200, essential: true });
      }
    },
    flyToRegion: (r) => {
      const map = mapRef.current;
      if (!map || r.lon === null || r.lat === null) return;
      map.flyTo({ center: [r.lon, r.lat], zoom: Math.max(map.getZoom(), 6), padding: panelPad(), duration: 1200, essential: true });
    },
    resetView: () => {
      mapRef.current?.flyTo({ center: center(), zoom: propsRef.current.compact ? 1.6 : 3, padding: propsRef.current.padding, duration: 1200 });
    },
    zoomBy: (delta) => {
      const map = mapRef.current;
      if (map) map.easeTo({ zoom: map.getZoom() + delta, duration: 300 });
    },
  }));

  // panele zasłaniające mapę: przesuń środek mapy
  // (porównujemy wartości, nie obiekt – nowy obiekt z tymi samymi liczbami nie może przerwać lotu kamery)
  const padKey = padding ? `${padding.left},${padding.right},${padding.top},${padding.bottom}` : '';
  useEffect(() => {
    const map = mapRef.current;
    const p = propsRef.current.padding;
    if (!map || !p) return;
    map.easeTo({ padding: p, duration: 300 });
  }, [padKey]);

  // MapLibre nadaje kontenerowi position: relative, więc pozycjonujemy opakowanie.
  return (
    <div className="absolute inset-0 isolate z-0">
      <div ref={container} className={compact ? 'hh-map is-compact h-full w-full' : 'hh-map h-full w-full'} />
    </div>
  );
}
