'use client';

import { useState } from 'react';

import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { SheetClose, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet';
import { mealLabel, providerLabel } from '@/lib/format';
import type { SearchFilters } from '@/lib/searchParams';
import type { FilterOptionsResponse } from '@/types/api';

interface Props {
  filters: SearchFilters;
  options: FilterOptionsResponse | undefined;
  onApply: (next: SearchFilters) => void;
}

const toggle = (list: string[], v: string) => (list.includes(v) ? list.filter((x) => x !== v) : [...list, v]);
const numOrUndef = (v: string) => (v === '' ? undefined : Math.max(0, Number(v)) || undefined);

function Section({ title, children }: { title: string; children: React.ReactNode }) {
  return (
    <fieldset className="flex flex-col gap-2">
      <legend className="mb-2 text-sm font-semibold">{title}</legend>
      {children}
    </fieldset>
  );
}

/** Pełne filtry w panelu od dołu. Zmiany trafiają do adresu dopiero po "Pokaż oferty". */
export function FiltersSheet({ filters, options, onApply }: Props) {
  const [draft, setDraft] = useState(filters);
  const set = (patch: Partial<SearchFilters>) => setDraft((d) => ({ ...d, ...patch }));

  return (
    <SheetContent aria-describedby="filters-desc">
      <div className="px-5 pb-3 pt-5">
        <SheetTitle>Filtry</SheetTitle>
        <SheetDescription id="filters-desc">Wybierz, czego szukasz. Puste pole oznacza „dowolne”.</SheetDescription>
      </div>

      <div className="flex flex-1 flex-col gap-6 overflow-y-auto px-5 pb-6">
        <Section title="Kraj">
          <div className="flex flex-wrap gap-2">
            {(options?.countries ?? []).map((c) => (
              <Chip key={c} selected={draft.countries.includes(c)} onClick={() => set({ countries: toggle(draft.countries, c) })}>
                {c}
              </Chip>
            ))}
          </div>
        </Section>

        <Section title="Wylot z">
          <div className="flex flex-wrap gap-2">
            {(options?.departure_cities ?? []).map((c) => (
              <Chip
                key={c}
                selected={draft.departureCities.includes(c)}
                onClick={() => set({ departureCities: toggle(draft.departureCities, c) })}
              >
                {c}
              </Chip>
            ))}
          </div>
        </Section>

        <Section title="Termin wyjazdu">
          <div className="grid grid-cols-2 gap-3">
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Od
              <Input type="date" value={draft.dateFrom ?? ''} onChange={(e) => set({ dateFrom: e.target.value || undefined })} />
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Do
              <Input type="date" value={draft.dateTo ?? ''} onChange={(e) => set({ dateTo: e.target.value || undefined })} />
            </label>
          </div>
        </Section>

        <Section title="Liczba nocy">
          <div className="grid grid-cols-2 gap-3">
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Od
              <Input type="number" inputMode="numeric" min={1} value={draft.nightsMin ?? ''} onChange={(e) => set({ nightsMin: numOrUndef(e.target.value) })} />
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Do
              <Input type="number" inputMode="numeric" min={1} value={draft.nightsMax ?? ''} onChange={(e) => set({ nightsMax: numOrUndef(e.target.value) })} />
            </label>
          </div>
        </Section>

        <Section title="Wyżywienie">
          <div className="flex flex-wrap gap-2">
            {(options?.meal_types ?? []).map((m) => (
              <Chip key={m} selected={draft.meals.includes(m)} onClick={() => set({ meals: toggle(draft.meals, m) })}>
                {mealLabel(m)}
              </Chip>
            ))}
          </div>
        </Section>

        <Section title="Standard hotelu">
          <div className="flex flex-wrap gap-2">
            {[3, 4, 5].map((s) => (
              <Chip key={s} selected={draft.starsMin === s} onClick={() => set({ starsMin: draft.starsMin === s ? undefined : s })}>
                {s === 5 ? '5★' : `${s}★ i więcej`}
              </Chip>
            ))}
          </div>
        </Section>

        <div className="grid grid-cols-2 gap-3">
          <label className="flex flex-col gap-1 text-sm font-semibold">
            Cena do (za osobę)
            <Input type="number" inputMode="numeric" min={0} step={100} placeholder="np. 4000" value={draft.priceMax ?? ''} onChange={(e) => set({ priceMax: numOrUndef(e.target.value) })} />
          </label>
          <label className="flex flex-col gap-1 text-sm font-semibold">
            Dorośli
            <Input type="number" inputMode="numeric" min={1} max={9} value={draft.adults ?? ''} onChange={(e) => set({ adults: numOrUndef(e.target.value) })} />
          </label>
          <label className="flex flex-col gap-1 text-sm font-semibold">
            Dzieci
            <Input
              type="number"
              inputMode="numeric"
              min={0}
              max={9}
              value={draft.children ?? ''}
              onChange={(e) => set({ children: e.target.value === '' ? undefined : Math.max(0, Math.floor(Number(e.target.value))) })}
            />
          </label>
        </div>

        <Section title="Biuro">
          <div className="flex flex-wrap gap-2">
            {(options?.providers ?? []).map((p) => (
              <Chip key={p} selected={draft.providers.includes(p)} onClick={() => set({ providers: toggle(draft.providers, p) })}>
                {providerLabel(p)}
              </Chip>
            ))}
          </div>
        </Section>
      </div>

      <div className="flex gap-3 border-t border-border px-5 pb-[max(1rem,env(safe-area-inset-bottom))] pt-3">
        <Button
          variant="outline"
          className="flex-1"
          onClick={() =>
            setDraft({ countries: [], departureCities: [], meals: [], providers: [], sort: draft.sort })
          }
        >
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
