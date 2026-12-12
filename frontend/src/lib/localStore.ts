'use client';

import { useSyncExternalStore } from 'react';

/**
 * Mały magazyn w localStorage, współdzielony między komponentami i kartami przeglądarki.
 * Na serwerze zwraca wartość domyślną.
 */
export function createLocalStore<T>(key: string, fallback: T) {
  const listeners = new Set<() => void>();
  let cachedRaw: string | null | undefined;
  let cachedValue: T = fallback;

  const read = (): T => {
    const raw = window.localStorage.getItem(key);
    if (raw !== cachedRaw) {
      cachedRaw = raw;
      try {
        const parsed = raw === null ? fallback : JSON.parse(raw);
        // Obiekty uzupełniamy domyślnymi polami (gdy dojdzie nowe ustawienie), tablice bierzemy wprost.
        cachedValue = Array.isArray(fallback) || typeof fallback !== 'object' ? parsed : { ...fallback, ...parsed };
      } catch {
        cachedValue = fallback;
      }
    }
    return cachedValue;
  };

  const subscribe = (cb: () => void) => {
    listeners.add(cb);
    const onStorage = (e: StorageEvent) => e.key === key && cb();
    window.addEventListener('storage', onStorage);
    return () => {
      listeners.delete(cb);
      window.removeEventListener('storage', onStorage);
    };
  };

  const set = (value: T | ((prev: T) => T)) => {
    const next = typeof value === 'function' ? (value as (p: T) => T)(read()) : value;
    window.localStorage.setItem(key, JSON.stringify(next));
    listeners.forEach((l) => l());
  };

  const useValue = () => useSyncExternalStore(subscribe, read, () => fallback);

  return { useValue, set, get: () => (typeof window === 'undefined' ? fallback : read()) };
}
