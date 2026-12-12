'use client';

import { createLocalStore } from './localStore';

/** Ustawienia wyglądu i wyszukiwania trzymane w tej przeglądarce (nie na serwerze). */
export interface Prefs {
  /** Domyślne filtry jako query string wyszukiwarki ("" = brak). */
  defaultSearch: string;
  /** Pokazywać cenę za wszystkich zamiast za osobę jako główną. */
  priceMode: 'per_person' | 'total';
  /** Widok wyników na komputerze. */
  resultsView: 'grid' | 'list';
  /** Ile ofert ładować naraz. */
  pageSize: number;
  /** Plakietki ocen okazji na kartach ofert. */
  showDealBadges: boolean;
  /** Pokaż panel filtrów obok wyników na komputerze. */
  desktopFiltersOpen: boolean;
}

export const DEFAULT_PREFS: Prefs = {
  defaultSearch: '',
  priceMode: 'per_person',
  resultsView: 'grid',
  pageSize: 24,
  showDealBadges: true,
  desktopFiltersOpen: true,
};

const store = createLocalStore<Prefs>('hh-prefs', DEFAULT_PREFS);

export function usePrefs(): [Prefs, (patch: Partial<Prefs>) => void] {
  const prefs = store.useValue();
  return [prefs, (patch) => store.set((p) => ({ ...p, ...patch }))];
}

export const getPrefs = store.get;
