'use client';

import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { formatPrice, mealLabel, providerLabel, transportLabel } from '@/lib/format';
import type { SearchFilters } from '@/lib/searchParams';
import { cn } from '@/lib/utils';
import type { FilterOptionsResponse } from '@/types/api';

interface Props {
  value: SearchFilters;
  options: FilterOptionsResponse | undefined;
  onChange: (patch: Partial<SearchFilters>) => void;
  /** dense = panel obok wyników na komputerze */
  dense?: boolean;
}

const toggle = (list: string[] | undefined, v: string) => {
  const l = list ?? [];
  return l.includes(v) ? l.filter((x) => x !== v) : [...l, v];
};
const numOrUndef = (v: string) => (v === '' ? undefined : Math.max(0, Number(v)) || undefined);

const iso = (d: Date) =>
  `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const monthFmt = new Intl.DateTimeFormat('pl-PL', { month: 'long' });

/** Szybkie zakresy dat: najbliższe dni i kolejne miesiące. */
function datePresets(now = new Date()) {
  const plus = (days: number) => new Date(now.getFullYear(), now.getMonth(), now.getDate() + days);
  const presets = [
    { label: 'Najbliższe 7 dni', from: iso(now), to: iso(plus(7)) },
    { label: '14 dni', from: iso(now), to: iso(plus(14)) },
    { label: '30 dni', from: iso(now), to: iso(plus(30)) },
  ];
  for (let i = 0; i < 9; i++) {
    const start = new Date(now.getFullYear(), now.getMonth() + i, 1);
    const end = new Date(start.getFullYear(), start.getMonth() + 1, 0);
    const name = monthFmt.format(start);
    presets.push({
      label: name.charAt(0).toUpperCase() + name.slice(1) + (start.getFullYear() !== now.getFullYear() ? ` ${start.getFullYear()}` : ''),
      from: iso(i === 0 ? now : start),
      to: iso(end),
    });
  }
  return presets;
}

const NIGHT_PRESETS = [
  { label: '3–5', min: 3, max: 5 },
  { label: '7', min: 7, max: 7 },
  { label: '7–8', min: 7, max: 8 },
  { label: '10–11', min: 10, max: 11 },
  { label: '14', min: 14, max: 14 },
  { label: '14+', min: 14, max: undefined },
];

const PRICE_PRESETS = [2000, 3000, 4000, 5000, 7000];

function Section({ title, children, hint, dense }: { title: string; children: React.ReactNode; hint?: string; dense?: boolean }) {
  return (
    <fieldset className={cn('flex flex-col gap-2', dense && 'gap-1.5')}>
      <legend className={cn('mb-2 text-sm font-semibold', dense && 'mb-1.5 text-[13px]')}>
        {title}
        {hint && <span className="ml-1.5 font-normal text-muted-foreground">{hint}</span>}
      </legend>
      {children}
    </fieldset>
  );
}

function Chips({ children }: { children: React.ReactNode }) {
  return <div className="flex flex-wrap gap-1.5">{children}</div>;
}

/** Wszystkie filtry wyszukiwarki. Ten sam formularz w panelu od dołu (telefon) i z boku (komputer). */
export function FiltersForm({ value: f, options, onChange: set, dense = false }: Props) {
  const chipCls = dense ? 'h-8 px-2.5 text-xs' : undefined;
  // Regiony pokazujemy dopiero po wyborze kraju (inaczej lista ma setki pozycji); zostawiamy też już wybrane.
  const regions = Array.from(
    new Set([...f.countries.flatMap((c) => options?.country_regions?.[c] ?? []), ...(f.regions ?? [])]),
  ).sort((a, b) => a.localeCompare(b, 'pl'));
  const presets = datePresets();
  const nightsKey = `${f.nightsMin ?? ''}-${f.nightsMax ?? ''}`;

  return (
    <div className={cn('flex flex-col', dense ? 'gap-5' : 'gap-6')}>
      <Section title="Hotel lub miejsce" dense={dense}>
        <Input
          type="search"
          placeholder="np. Hurghada, Rixos, Kreta"
          value={f.query ?? ''}
          onChange={(e) => set({ query: e.target.value || undefined })}
          className={dense ? 'h-9' : undefined}
        />
      </Section>

      <Section title="Kraj" dense={dense}>
        <Chips>
          {(options?.countries ?? []).map((c) => (
            <Chip
              key={c}
              className={chipCls}
              selected={f.countries.includes(c)}
              onClick={() => {
                const countries = toggle(f.countries, c);
                // regiony spoza wybranych krajów nie mają sensu
                const allowed = new Set(countries.flatMap((x) => options?.country_regions?.[x] ?? []));
                set({ countries, regions: countries.length ? (f.regions ?? []).filter((r) => allowed.has(r)) : f.regions });
              }}
            >
              {c}
            </Chip>
          ))}
        </Chips>
      </Section>

      {regions.length > 0 && (
        <Section title="Region" dense={dense}>
          <Chips>
            {regions.map((r) => (
              <Chip key={r} className={chipCls} selected={f.regions?.includes(r)} onClick={() => set({ regions: toggle(f.regions, r) })}>
                {r}
              </Chip>
            ))}
          </Chips>
        </Section>
      )}

      <Section title="Wylot z" dense={dense}>
        <Chips>
          {(options?.departure_cities ?? []).map((c) => (
            <Chip key={c} className={chipCls} selected={f.departureCities.includes(c)} onClick={() => set({ departureCities: toggle(f.departureCities, c) })}>
              {c}
            </Chip>
          ))}
        </Chips>
      </Section>

      <Section title="Termin wyjazdu" dense={dense}>
        <Chips>
          {presets.map((p) => {
            const selected = f.dateFrom === p.from && f.dateTo === p.to;
            return (
              <Chip
                key={p.label}
                className={chipCls}
                selected={selected}
                onClick={() => set(selected ? { dateFrom: undefined, dateTo: undefined } : { dateFrom: p.from, dateTo: p.to })}
              >
                {p.label}
              </Chip>
            );
          })}
        </Chips>
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Od
            <Input type="date" className={dense ? 'h-9' : undefined} value={f.dateFrom ?? ''} onChange={(e) => set({ dateFrom: e.target.value || undefined })} />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Do
            <Input type="date" className={dense ? 'h-9' : undefined} value={f.dateTo ?? ''} onChange={(e) => set({ dateTo: e.target.value || undefined })} />
          </label>
        </div>
      </Section>

      <Section title="Liczba nocy" dense={dense}>
        <Chips>
          {NIGHT_PRESETS.map((p) => {
            const key = `${p.min}-${p.max ?? ''}`;
            const selected = nightsKey === key;
            return (
              <Chip
                key={p.label}
                className={chipCls}
                selected={selected}
                onClick={() => set(selected ? { nightsMin: undefined, nightsMax: undefined } : { nightsMin: p.min, nightsMax: p.max })}
              >
                {p.label}
              </Chip>
            );
          })}
        </Chips>
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Od
            <Input type="number" inputMode="numeric" min={1} className={dense ? 'h-9' : undefined} value={f.nightsMin ?? ''} onChange={(e) => set({ nightsMin: numOrUndef(e.target.value) })} />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Do
            <Input type="number" inputMode="numeric" min={1} className={dense ? 'h-9' : undefined} value={f.nightsMax ?? ''} onChange={(e) => set({ nightsMax: numOrUndef(e.target.value) })} />
          </label>
        </div>
      </Section>

      <Section title="Cena za osobę" dense={dense}>
        <Chips>
          {PRICE_PRESETS.map((p) => (
            <Chip key={p} className={chipCls} selected={f.priceMax === p && !f.priceMin} onClick={() => set({ priceMin: undefined, priceMax: f.priceMax === p ? undefined : p })}>
              do {formatPrice(p)}
            </Chip>
          ))}
        </Chips>
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Od (zł)
            <Input type="number" inputMode="numeric" min={0} step={100} className={dense ? 'h-9' : undefined} value={f.priceMin ?? ''} onChange={(e) => set({ priceMin: numOrUndef(e.target.value) })} />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Do (zł)
            <Input type="number" inputMode="numeric" min={0} step={100} className={dense ? 'h-9' : undefined} value={f.priceMax ?? ''} onChange={(e) => set({ priceMax: numOrUndef(e.target.value) })} />
          </label>
        </div>
      </Section>

      <Section title="Ocena okazji" hint="(cena vs podobne oferty)" dense={dense}>
        <Chips>
          {[
            { label: 'Każda', v: undefined },
            { label: 'Typowa i lepsze (45+)', v: 45 },
            { label: 'Dobra cena (62+)', v: 62 },
            { label: 'Super okazja (80+)', v: 80 },
          ].map((o) => (
            <Chip key={o.label} className={chipCls} selected={f.dealMin === o.v} onClick={() => set({ dealMin: o.v })}>
              {o.label}
            </Chip>
          ))}
        </Chips>
      </Section>

      <Section title="Wyżywienie" dense={dense}>
        <Chips>
          {(options?.meal_types ?? []).map((m) => (
            <Chip key={m} className={chipCls} selected={f.meals.includes(m)} onClick={() => set({ meals: toggle(f.meals, m) })}>
              {mealLabel(m)}
            </Chip>
          ))}
        </Chips>
      </Section>

      <Section title="Standard hotelu" dense={dense}>
        <Chips>
          {[3, 4, 5].map((s) => (
            <Chip key={s} className={chipCls} selected={f.starsMin === s} onClick={() => set({ starsMin: f.starsMin === s ? undefined : s })}>
              {s === 5 ? '5★' : `${s}★ i więcej`}
            </Chip>
          ))}
        </Chips>
      </Section>

      <Section title="Ocena gości" dense={dense}>
        <Chips>
          {[7, 8, 8.5, 9].map((r) => (
            <Chip key={r} className={chipCls} selected={f.ratingMin === r} onClick={() => set({ ratingMin: f.ratingMin === r ? undefined : r })}>
              {r.toLocaleString('pl-PL')}+
            </Chip>
          ))}
        </Chips>
      </Section>

      <Section title="Osoby" dense={dense}>
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Dorośli
            <Input type="number" inputMode="numeric" min={1} max={9} className={dense ? 'h-9' : undefined} value={f.adults ?? ''} onChange={(e) => set({ adults: numOrUndef(e.target.value) })} />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Dzieci
            <Input
              type="number"
              inputMode="numeric"
              min={0}
              max={9}
              className={dense ? 'h-9' : undefined}
              value={f.children ?? ''}
              onChange={(e) => set({ children: e.target.value === '' ? undefined : Math.max(0, Math.floor(Number(e.target.value))) })}
            />
          </label>
        </div>
      </Section>

      {(options?.transport_types?.length ?? 0) > 1 && (
        <Section title="Dojazd" dense={dense}>
          <Chips>
            {options!.transport_types.map((t) => (
              <Chip key={t} className={chipCls} selected={f.transport === t} onClick={() => set({ transport: f.transport === t ? undefined : t })}>
                {transportLabel(t)}
              </Chip>
            ))}
          </Chips>
        </Section>
      )}

      <Section title="Biuro" dense={dense}>
        <Chips>
          {(options?.providers ?? []).map((p) => (
            <Chip key={p} className={chipCls} selected={f.providers.includes(p)} onClick={() => set({ providers: toggle(f.providers, p) })}>
              {providerLabel(p)}
            </Chip>
          ))}
        </Chips>
      </Section>
    </div>
  );
}
