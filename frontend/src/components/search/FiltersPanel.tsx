'use client';

import { useEffect, useRef, useState } from 'react';

import { Button } from '@/components/ui/button';
import { countActive, EMPTY_FILTERS, serializeFilters, type SearchFilters } from '@/lib/searchParams';
import type { FilterOptionsResponse } from '@/types/api';
import { FiltersForm } from './FiltersForm';

interface Props {
  filters: SearchFilters;
  options: FilterOptionsResponse | undefined;
  onApply: (next: SearchFilters) => void;
}

/**
 * Filtry na stałe obok wyników (komputer). Wyniki odświeżają się same: kliknięcia od razu,
 * wpisywane liczby i tekst po krótkiej przerwie w pisaniu.
 */
export function FiltersPanel({ filters, options, onApply }: Props) {
  const [draft, setDraft] = useState(filters);
  const external = serializeFilters(filters);
  const [lastExternal, setLastExternal] = useState(external);
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Adres zmienił się z zewnątrz (np. wstecz, zapisane wyszukiwanie) -> wczytaj go do formularza.
  if (external !== lastExternal) {
    setLastExternal(external);
    if (external !== serializeFilters(draft)) setDraft(filters);
  }

  useEffect(() => () => {
    if (timer.current) clearTimeout(timer.current);
  }, []);

  const change = (patch: Partial<SearchFilters>) => {
    const next = { ...draft, ...patch };
    setDraft(next);
    const typed = ['query', 'nightsMin', 'nightsMax', 'priceMin', 'priceMax', 'adults', 'children'].some((k) => k in patch);
    if (timer.current) clearTimeout(timer.current);
    const apply = () => onApply(next);
    if (typed) timer.current = setTimeout(apply, 500);
    else apply();
  };

  const active = countActive(draft);

  return (
    <div className="flex flex-col gap-4">
      <div className="flex items-center justify-between">
        <h2 className="text-base font-bold">Filtry{active > 0 && <span className="ml-1 text-muted-foreground">({active})</span>}</h2>
        {active > 0 && (
          <Button variant="link" size="sm" className="h-auto px-0" onClick={() => change({ ...EMPTY_FILTERS, sort: draft.sort })}>
            Wyczyść wszystko
          </Button>
        )}
      </div>
      <FiltersForm value={draft} options={options} onChange={change} dense />
    </div>
  );
}
