'use client';

import { useId, useState } from 'react';
import { Search, X } from 'lucide-react';

import { Chip } from '@/components/ui/chip';
import { cn } from '@/lib/utils';

const plain = (s: string) =>
  s
    .toLowerCase()
    .replace(/ł/g, 'l')
    .normalize('NFD')
    .replace(/\p{Diacritic}/gu, '');

interface Props {
  options: string[];
  counts?: Record<string, number>;
  selected: string[];
  onChange: (next: string[]) => void;
  popularCount?: number;
  dense?: boolean;
}

/** Kraje jako wyszukiwarka + kilka najpopularniejszych (najwięcej ofert) zamiast 20 przycisków. */
export function CountryPicker({ options, counts = {}, selected, onChange, popularCount = 6, dense }: Props) {
  const [q, setQ] = useState('');
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const listId = useId();
  const chipCls = dense ? 'h-8 px-2.5 text-xs' : undefined;

  const popular = [...options]
    .filter((c) => (counts[c] ?? 0) > 0)
    .sort((a, b) => (counts[b] ?? 0) - (counts[a] ?? 0))
    .slice(0, popularCount);
  const quick = Array.from(new Set([...selected, ...popular]));
  const matches = q.trim()
    ? options.filter((c) => plain(c).includes(plain(q.trim()))).slice(0, 8)
    : [];

  const toggle = (c: string) => onChange(selected.includes(c) ? selected.filter((x) => x !== c) : [...selected, c]);
  const pick = (c: string) => {
    if (!selected.includes(c)) onChange([...selected, c]);
    setQ('');
    setOpen(false);
  };

  return (
    <div className="flex flex-col gap-2">
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted-foreground" aria-hidden="true" />
        <input
          type="text"
          role="combobox"
          aria-expanded={open && matches.length > 0}
          aria-controls={listId}
          aria-autocomplete="list"
          aria-label="Szukaj kraju"
          placeholder="Szukaj kraju, np. Grecja"
          value={q}
          onChange={(e) => {
            setQ(e.target.value);
            setOpen(true);
            setActive(0);
          }}
          onFocus={() => setOpen(true)}
          onBlur={() => setTimeout(() => setOpen(false), 120)}
          onKeyDown={(e) => {
            if (e.key === 'ArrowDown') {
              e.preventDefault();
              setActive((a) => Math.min(a + 1, matches.length - 1));
            } else if (e.key === 'ArrowUp') {
              e.preventDefault();
              setActive((a) => Math.max(a - 1, 0));
            } else if (e.key === 'Enter' && matches[active]) {
              e.preventDefault();
              pick(matches[active]);
            } else if (e.key === 'Escape') setOpen(false);
          }}
          className={cn(
            'w-full rounded-lg border border-input bg-card pl-9 pr-3 text-sm outline-none focus-visible:border-ring focus-visible:ring-[3px] focus-visible:ring-ring/50',
            dense ? 'h-9' : 'h-10',
          )}
        />
        {open && matches.length > 0 && (
          <ul id={listId} role="listbox" className="absolute inset-x-0 top-full z-30 mt-1 overflow-hidden rounded-lg border border-border bg-popover shadow-lg">
            {matches.map((c, i) => (
              <li
                key={c}
                role="option"
                aria-selected={i === active}
                onMouseDown={(e) => {
                  e.preventDefault();
                  pick(c);
                }}
                onMouseEnter={() => setActive(i)}
                className={cn('flex cursor-pointer justify-between px-3 py-2 text-sm', i === active && 'bg-secondary')}
              >
                <span>
                  {c}
                  {selected.includes(c) && <span className="ml-1 text-xs text-muted-foreground">(wybrany)</span>}
                </span>
                {counts[c] ? <span className="tabular text-xs text-muted-foreground">{counts[c]}</span> : null}
              </li>
            ))}
          </ul>
        )}
        {open && q.trim() && matches.length === 0 && (
          <p className="absolute inset-x-0 top-full z-30 mt-1 rounded-lg border border-border bg-popover px-3 py-2 text-sm text-muted-foreground shadow-lg">
            Brak takiego kraju w ofertach.
          </p>
        )}
      </div>
      {quick.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {quick.map((c) => {
            const on = selected.includes(c);
            return (
              <Chip key={c} className={chipCls} selected={on} onClick={() => toggle(c)}>
                {c}
                {on ? <X className="size-3" aria-hidden="true" /> : counts[c] ? <span className="text-[11px] opacity-60">{counts[c]}</span> : null}
              </Chip>
            );
          })}
        </div>
      )}
    </div>
  );
}
