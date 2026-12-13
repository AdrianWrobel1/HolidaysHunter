'use client';

import { useQuery } from '@tanstack/react-query';
import { useEffect, useId, useState } from 'react';
import { X } from 'lucide-react';

import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { type PlaceHit, fetchAirports, searchPlaces } from '@/lib/flights';

const short = (name: string) => name.split(' (')[0];
const MAIN = ['WAW', 'KRK', 'KTW', 'GDN', 'WRO', 'POZ'];

/** Wybór lotnisk wylotu (wielokrotny). Pusta lista = wszystkie. */
export function AirportChips({
  value,
  onChange,
  allLabel,
  single,
}: {
  value: string[];
  onChange: (v: string[]) => void;
  allLabel?: string;
  single?: boolean;
}) {
  const airports = useQuery({ queryKey: ['flight-airports'], queryFn: fetchAirports, staleTime: Infinity });
  const [more, setMore] = useState(false);
  const all = airports.data ?? [];
  const list = more ? all : all.filter((a) => MAIN.includes(a.code) || value.includes(a.code));
  const hidden = all.length - list.length;
  const toggle = (code: string) => {
    if (single) return onChange([code]);
    onChange(value.includes(code) ? value.filter((c) => c !== code) : [...value, code]);
  };
  return (
    <div className="-mx-1 flex flex-wrap gap-1.5 px-1">
      {allLabel && (
        <Chip selected={value.length === 0} onClick={() => onChange([])}>
          {allLabel}
        </Chip>
      )}
      {list.map((a) => (
        <Chip key={a.code} selected={value.includes(a.code)} onClick={() => toggle(a.code)} title={a.name}>
          {short(a.name)}
        </Chip>
      ))}
      {hidden > 0 && (
        <Chip onClick={() => setMore(true)} className="text-muted-foreground">
          +{hidden} więcej
        </Chip>
      )}
    </div>
  );
}

export function Toggle({ label, checked, onChange }: { label: string; checked: boolean; onChange: (v: boolean) => void }) {
  const id = useId();
  return (
    <label htmlFor={id} className="flex cursor-pointer items-center gap-2 text-sm">
      <Switch id={id} checked={checked} onCheckedChange={onChange} />
      {label}
    </label>
  );
}

/** Wyszukiwarka miasta docelowego (nazwy po polsku). */
export function PlacePicker({
  value,
  label,
  onSelect,
  onClear,
  placeholder = 'Dokąd? np. Barcelona',
}: {
  value: string | null;
  label?: string | null;
  onSelect: (p: PlaceHit) => void;
  onClear?: () => void;
  placeholder?: string;
}) {
  const [q, setQ] = useState('');
  const [debounced, setDebounced] = useState('');
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const t = setTimeout(() => setDebounced(q.trim()), 250);
    return () => clearTimeout(t);
  }, [q]);
  const hits = useQuery({ queryKey: ['flight-places', debounced], queryFn: () => searchPlaces(debounced), enabled: debounced.length >= 2 });

  if (value) {
    return (
      <div className="flex h-11 items-center justify-between gap-2 rounded-lg border border-input bg-card px-3 text-sm">
        <span className="truncate">
          <span className="font-semibold">{label || value}</span> <span className="text-muted-foreground">{value}</span>
        </span>
        {onClear && (
          <button type="button" onClick={onClear} aria-label="Wyczyść" className="text-muted-foreground hover:text-foreground">
            <X className="size-4" />
          </button>
        )}
      </div>
    );
  }
  return (
    <div className="relative">
      <Input
        value={q}
        placeholder={placeholder}
        onChange={(e) => {
          setQ(e.target.value);
          setOpen(true);
        }}
        onFocus={() => setOpen(true)}
        onBlur={() => setTimeout(() => setOpen(false), 150)}
        aria-label={placeholder}
      />
      {open && hits.data && hits.data.length > 0 && (
        <ul className="absolute inset-x-0 top-12 z-30 max-h-72 overflow-auto rounded-lg border border-border bg-popover p-1 shadow-lg">
          {hits.data.map((p) => (
            <li key={p.code}>
              <button
                type="button"
                className="flex w-full items-center justify-between gap-2 rounded-md px-3 py-2 text-left text-sm hover:bg-secondary"
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => {
                  onSelect(p);
                  setQ('');
                  setOpen(false);
                }}
              >
                <span>
                  <span className="font-medium">{p.name}</span>
                  {p.country && <span className="text-muted-foreground"> · {p.country}</span>}
                </span>
                <span className="text-xs text-muted-foreground">{p.code}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
