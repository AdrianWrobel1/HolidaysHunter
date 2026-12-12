'use client';

import { createLocalStore } from './localStore';

export const MAX_COMPARE = 4;

const store = createLocalStore<string[]>('hh-compare', []);

/** Oferty wybrane do porównania (maks. 4), pamiętane w przeglądarce. */
export function useCompare() {
  const ids = store.useValue();
  return {
    ids,
    has: (id: string) => ids.includes(id),
    full: ids.length >= MAX_COMPARE,
    toggle: (id: string) =>
      store.set((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id].slice(-MAX_COMPARE))),
    remove: (id: string) => store.set((prev) => prev.filter((x) => x !== id)),
    clear: () => store.set([]),
  };
}
