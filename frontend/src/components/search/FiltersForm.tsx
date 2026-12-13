'use client';

import { useId, useState } from 'react';
import { ChevronDown, X } from 'lucide-react';

import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { formatPrice, mealLabel, providerLabel, transportLabel } from '@/lib/format';
import { BEACH_OPTIONS, FILTER_TAGS, TAG_BY_CODE, TRANSFER_OPTIONS } from '@/lib/hotelInfo';
import type { SearchFilters } from '@/lib/searchParams';
import { cn } from '@/lib/utils';
import type { FilterOptionsResponse } from '@/types/api';
import { CountryPicker } from './CountryPicker';
import { DateRangeSlider } from './DateRangeSlider';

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

interface GroupProps {
  title: string;
  /** Co jest wybrane w tej grupie (pokazujemy w nagłówku, gdy zwinięta). */
  summary?: string;
  defaultOpen?: boolean;
  children: React.ReactNode;
  dense?: boolean;
}

/** Grupa filtrów, którą można zwinąć. Nagłówek mówi, co w niej wybrano. */
function Group({ title, summary, defaultOpen, children, dense }: GroupProps) {
  const [open, setOpen] = useState(defaultOpen ?? !!summary);
  const id = useId();
  return (
    <section className="border-b border-border last:border-0">
      <h3>
        <button
          type="button"
          aria-expanded={open}
          aria-controls={id}
          onClick={() => setOpen((o) => !o)}
          className={cn('flex w-full items-center gap-2 text-left', dense ? 'py-2.5' : 'py-3.5')}
        >
          <span className={cn('font-semibold', dense ? 'text-[13px]' : 'text-[15px]')}>{title}</span>
          {summary && !open && <span className="min-w-0 flex-1 truncate text-xs text-muted-foreground">{summary}</span>}
          <ChevronDown className={cn('ml-auto size-4 flex-none text-muted-foreground transition-transform', open && 'rotate-180')} aria-hidden="true" />
        </button>
      </h3>
      <div id={id} hidden={!open} className={cn('flex flex-col', dense ? 'gap-3 pb-3.5' : 'gap-4 pb-5')}>
        {children}
      </div>
    </section>
  );
}

function Field({ label, hint, children }: { label: string; hint?: string; children: React.ReactNode }) {
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="mb-1.5 text-xs font-semibold text-muted-foreground">
        {label}
        {hint && <span className="ml-1 font-normal">{hint}</span>}
      </legend>
      {children}
    </fieldset>
  );
}

function Chips({ children }: { children: React.ReactNode }) {
  return <div className="flex flex-wrap gap-1.5">{children}</div>;
}

const dm = new Intl.DateTimeFormat('pl-PL', { day: 'numeric', month: 'short' });
const shortDate = (s?: string) => (s ? dm.format(new Date(s)).replace('.', '') : '…');
const join = (parts: (string | number | false | undefined | null)[]) => parts.filter(Boolean).join(' · ') || undefined;

export const VALUE_PRESETS = [10, 15, 20, 30];

/** Wszystkie filtry wyszukiwarki w zwijanych grupach. Ten sam formularz w panelu od dołu (telefon) i z boku (komputer). */
export function FiltersForm({ value: f, options, onChange: set, dense = false }: Props) {
  const chipCls = dense ? 'h-8 px-2.5 text-xs' : undefined;
  const inputCls = dense ? 'h-9' : undefined;
  // Regiony pokazujemy dopiero po wyborze kraju (inaczej lista ma setki pozycji); zostawiamy też już wybrane.
  const regions = Array.from(
    new Set([...f.countries.flatMap((c) => options?.country_regions?.[c] ?? []), ...(f.regions ?? [])]),
  ).sort((a, b) => a.localeCompare(b, 'pl'));
  const presets = datePresets();
  const nightsKey = `${f.nightsMin ?? ''}-${f.nightsMax ?? ''}`;
  const airports = options?.departure_airports ?? {};

  return (
    <div className="flex flex-col">
      <Group title="Dokąd" dense={dense} defaultOpen summary={join([f.query && `„${f.query}”`, ...f.countries, ...(f.regions ?? [])])}>
        <CountryPicker
          dense={dense}
          options={options?.countries ?? []}
          counts={options?.country_counts}
          selected={f.countries}
          onChange={(countries) => {
            // regiony spoza wybranych krajów nie mają sensu
            const allowed = new Set(countries.flatMap((x) => options?.country_regions?.[x] ?? []));
            set({ countries, regions: countries.length ? (f.regions ?? []).filter((r) => allowed.has(r)) : f.regions });
          }}
        />
        {regions.length > 0 && (
          <Field label="Region">
            <Chips>
              {regions.map((r) => (
                <Chip key={r} className={chipCls} selected={f.regions?.includes(r)} onClick={() => set({ regions: toggle(f.regions, r) })}>
                  {r}
                </Chip>
              ))}
            </Chips>
          </Field>
        )}
        <Field label="Hotel lub miejsce">
          <Input type="search" placeholder="np. Hurghada, Rixos, Kreta" value={f.query ?? ''} onChange={(e) => set({ query: e.target.value || undefined })} className={inputCls} />
        </Field>
      </Group>

      <Group title="Skąd" dense={dense} summary={join(f.departureCities)}>
        <Chips>
          {(options?.departure_cities ?? []).map((c) => (
            <Chip
              key={c}
              className={chipCls}
              selected={f.departureCities.includes(c)}
              title={airports[c]?.length > 1 ? `Obejmuje: ${airports[c].join(', ')}` : undefined}
              onClick={() => set({ departureCities: toggle(f.departureCities, c) })}
            >
              {c}
            </Chip>
          ))}
        </Chips>
      </Group>

      <Group
        title="Kiedy"
        dense={dense}
        defaultOpen
        summary={join([
          (f.dateFrom || f.dateTo) && `${shortDate(f.dateFrom)} – ${shortDate(f.dateTo)}`,
          (f.nightsMin || f.nightsMax) && `${f.nightsMin ?? '…'}–${f.nightsMax ?? '…'} nocy`,
        ])}
      >
        <Field label="Wylot między">
          <DateRangeSlider from={f.dateFrom} to={f.dateTo} onChange={(dateFrom, dateTo) => set({ dateFrom, dateTo })} />
          <Chips>
            {presets.map((p) => {
              const selected = f.dateFrom === p.from && f.dateTo === p.to;
              return (
                <Chip
                  key={p.label}
                  className="h-7 px-2.5 text-xs"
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
              Od (kalendarz)
              <Input type="date" className={inputCls} value={f.dateFrom ?? ''} onChange={(e) => set({ dateFrom: e.target.value || undefined })} />
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Do
              <Input type="date" className={inputCls} value={f.dateTo ?? ''} onChange={(e) => set({ dateTo: e.target.value || undefined })} />
            </label>
          </div>
        </Field>
        <Field label="Liczba nocy">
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
              <Input type="number" inputMode="numeric" min={1} className={inputCls} value={f.nightsMin ?? ''} onChange={(e) => set({ nightsMin: numOrUndef(e.target.value) })} />
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Do
              <Input type="number" inputMode="numeric" min={1} className={inputCls} value={f.nightsMax ?? ''} onChange={(e) => set({ nightsMax: numOrUndef(e.target.value) })} />
            </label>
          </div>
        </Field>
      </Group>

      <Group
        title="Budżet i okazja"
        dense={dense}
        summary={join([
          (f.priceMin || f.priceMax) && `${f.priceMin ?? 0}–${f.priceMax ?? '∞'} zł/os.`,
          f.priceTotalMax && `do ${f.priceTotalMax} zł razem`,
          f.valueMin && `${f.valueMin}%+ taniej`,
          f.dealMin && `okazja ${f.dealMin}+`,
        ])}
      >
        <Field label="Budżet za cały wyjazd" hint="(cena oferty za wszystkich)">
          <Input
            type="number"
            inputMode="numeric"
            min={0}
            step={500}
            placeholder="np. 12000"
            className={inputCls}
            value={f.priceTotalMax ?? ''}
            onChange={(e) => set({ priceTotalMax: numOrUndef(e.target.value) })}
          />
        </Field>
        <Field label="Cena za osobę">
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
              <Input type="number" inputMode="numeric" min={0} step={100} className={inputCls} value={f.priceMin ?? ''} onChange={(e) => set({ priceMin: numOrUndef(e.target.value) })} />
            </label>
            <label className="flex flex-col gap-1 text-xs text-muted-foreground">
              Do (zł)
              <Input type="number" inputMode="numeric" min={0} step={100} className={inputCls} value={f.priceMax ?? ''} onChange={(e) => set({ priceMax: numOrUndef(e.target.value) })} />
            </label>
          </div>
        </Field>
        <Field label="Taniej niż zwykle" hint="(vs mediana podobnych ofert)">
          <Chips>
            <Chip className={chipCls} selected={!f.valueMin} onClick={() => set({ valueMin: undefined })}>
              Każda
            </Chip>
            {VALUE_PRESETS.map((v) => (
              <Chip key={v} className={chipCls} selected={f.valueMin === v} onClick={() => set({ valueMin: f.valueMin === v ? undefined : v })}>
                o {v}%+
              </Chip>
            ))}
          </Chips>
        </Field>
        {f.dealMin !== undefined && (
          <Field label="Ocena okazji (stary filtr)">
            <Chips>
              <Chip className={chipCls} selected onClick={() => set({ dealMin: undefined })}>
                {f.dealMin}+ <X className="size-3" aria-hidden="true" />
              </Chip>
            </Chips>
          </Field>
        )}
      </Group>

      <Group
        title="Hotel i wyżywienie"
        dense={dense}
        summary={join([...f.meals.map((m) => mealLabel(m, 'short')), f.starsMin && `${f.starsMin}★+`, f.ratingMin && `ocena ${f.ratingMin}+`])}
      >
        <Field label="Wyżywienie">
          <Chips>
            {(options?.meal_types ?? []).map((m) => (
              <Chip key={m} className={chipCls} selected={f.meals.includes(m)} onClick={() => set({ meals: toggle(f.meals, m) })}>
                {mealLabel(m)}
              </Chip>
            ))}
          </Chips>
        </Field>
        <Field label="Standard hotelu">
          <Chips>
            {[3, 4, 5].map((s) => (
              <Chip key={s} className={chipCls} selected={f.starsMin === s} onClick={() => set({ starsMin: f.starsMin === s ? undefined : s })}>
                {s === 5 ? '5★' : `${s}★ i więcej`}
              </Chip>
            ))}
          </Chips>
        </Field>
        <Field label="Ocena gości">
          <Chips>
            {[7, 8, 8.5, 9].map((r) => (
              <Chip key={r} className={chipCls} selected={f.ratingMin === r} onClick={() => set({ ratingMin: f.ratingMin === r ? undefined : r })}>
                {r.toLocaleString('pl-PL')}+
              </Chip>
            ))}
          </Chips>
        </Field>
      </Group>

      <Group
        title="Plaża, transfer, dla dzieci"
        dense={dense}
        summary={join([
          f.beachMax && `plaża ${BEACH_OPTIONS.find((o) => o.value === f.beachMax)?.label ?? `do ${f.beachMax} m`}`,
          f.transferMax && `transfer do ${f.transferMax} min`,
          ...(f.hotelTags ?? []).map((t) => TAG_BY_CODE[t]?.short ?? t),
        ])}
      >
        <Field label="Odległość od plaży" hint="(mapa OpenStreetMap; bez pomiaru liczy się „przy plaży” od biura)">
          <Chips>
            {BEACH_OPTIONS.map((o) => (
              <Chip key={o.value} className={chipCls} selected={f.beachMax === o.value} onClick={() => set({ beachMax: f.beachMax === o.value ? undefined : o.value })}>
                {o.label}
              </Chip>
            ))}
          </Chips>
        </Field>
        <Field label="Transfer z lotniska" hint="(czas jazdy autem, bez postojów autokaru)">
          <Chips>
            {TRANSFER_OPTIONS.map((o) => (
              <Chip key={o.value} className={chipCls} selected={f.transferMax === o.value} onClick={() => set({ transferMax: f.transferMax === o.value ? undefined : o.value })}>
                {o.label}
              </Chip>
            ))}
          </Chips>
        </Field>
        <Field label="W hotelu" hint="(wg opisów biur; wybrane muszą być wszystkie)">
          <Chips>
            {FILTER_TAGS.map((t) => (
              <Chip key={t.code} className={chipCls} selected={f.hotelTags?.includes(t.code)} onClick={() => set({ hotelTags: toggle(f.hotelTags, t.code) })}>
                <span aria-hidden="true">{t.icon}</span> {t.label}
              </Chip>
            ))}
          </Chips>
        </Field>
      </Group>

      <Group title="Kto jedzie" dense={dense} summary={join([f.adults && `${f.adults} dor.`, f.children !== undefined && `${f.children} dzieci`])}>
        <div className="grid grid-cols-2 gap-2">
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Dorośli
            <Input type="number" inputMode="numeric" min={1} max={9} className={inputCls} value={f.adults ?? ''} onChange={(e) => set({ adults: numOrUndef(e.target.value) })} />
          </label>
          <label className="flex flex-col gap-1 text-xs text-muted-foreground">
            Dzieci
            <Input
              type="number"
              inputMode="numeric"
              min={0}
              max={9}
              className={inputCls}
              value={f.children ?? ''}
              onChange={(e) => set({ children: e.target.value === '' ? undefined : Math.max(0, Math.floor(Number(e.target.value))) })}
            />
          </label>
        </div>
      </Group>

      <Group title="Biuro i dojazd" dense={dense} summary={join([...f.providers.map(providerLabel), f.transport && transportLabel(f.transport)])}>
        <Field label="Biuro">
          <Chips>
            {(options?.providers ?? []).map((p) => (
              <Chip key={p} className={chipCls} selected={f.providers.includes(p)} onClick={() => set({ providers: toggle(f.providers, p) })}>
                {providerLabel(p)}
              </Chip>
            ))}
          </Chips>
        </Field>
        {(options?.transport_types?.length ?? 0) > 1 && (
          <Field label="Dojazd">
            <Chips>
              {options!.transport_types.map((t) => (
                <Chip key={t} className={chipCls} selected={f.transport === t} onClick={() => set({ transport: f.transport === t ? undefined : t })}>
                  {transportLabel(t)}
                </Chip>
              ))}
            </Chips>
          </Field>
        )}
      </Group>
    </div>
  );
}
