'use client';

import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { SheetClose, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet';
import { EMPTY_FILTERS, type SearchFilters } from '@/lib/searchParams';
import type { FilterOptionsResponse } from '@/types/api';
import { FiltersForm } from './FiltersForm';

interface Props {
  filters: SearchFilters;
  options: FilterOptionsResponse | undefined;
  onApply: (next: SearchFilters) => void;
}

/** Pełne filtry w panelu od dołu (telefon). Zmiany trafiają do adresu dopiero po "Pokaż oferty". */
export function FiltersSheet({ filters, options, onApply }: Props) {
  const [draft, setDraft] = useState(filters);

  return (
    <SheetContent aria-describedby="filters-desc">
      <div className="px-5 pb-3 pt-5">
        <SheetTitle>Filtry</SheetTitle>
        <SheetDescription id="filters-desc">Wybierz, czego szukasz. Puste pole oznacza „dowolne”.</SheetDescription>
      </div>

      <div className="flex-1 overflow-y-auto px-5 pb-6">
        <FiltersForm value={draft} options={options} onChange={(patch) => setDraft((d) => ({ ...d, ...patch }))} />
      </div>

      <div className="flex gap-3 border-t border-border px-5 pb-[max(1rem,env(safe-area-inset-bottom))] pt-3">
        <Button variant="outline" className="flex-1" onClick={() => setDraft({ ...EMPTY_FILTERS, sort: draft.sort })}>
          Wyczyść
        </Button>
        <SheetClose asChild>
          <Button className="flex-[2]" onClick={() => onApply(draft)}>
            Pokaż oferty
          </Button>
        </SheetClose>
      </div>
    </SheetContent>
  );
}
