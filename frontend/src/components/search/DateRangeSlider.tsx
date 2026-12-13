'use client';

import { useState } from 'react';

import { cn } from '@/lib/utils';

const DAY = 24 * 3600_000;
const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const fromIso = (s: string) => {
  const [y, m, d] = s.split('-').map(Number);
  return new Date(y, m - 1, d);
};
const label = new Intl.DateTimeFormat('pl-PL', { day: 'numeric', month: 'short' });
const monthLabel = new Intl.DateTimeFormat('pl-PL', { month: 'short' });

interface Props {
  from?: string;
  to?: string;
  onChange: (from: string | undefined, to: string | undefined) => void;
  /** Ile dni do przodu obejmuje suwak. */
  days?: number;
}

/**
 * Suwak z dwoma uchwytami: od dziś do roku do przodu, krok jeden dzień.
 * Zmiana trafia do filtrów po puszczeniu uchwytu (nie przy każdym pikselu).
 */
export function DateRangeSlider({ from, to, onChange, days = 365 }: Props) {
  const today = new Date();
  today.setHours(0, 0, 0, 0);
  const toIndex = (s?: string) => (s ? Math.max(0, Math.min(days, Math.round((fromIso(s).getTime() - today.getTime()) / DAY))) : undefined);
  const extKey = `${from ?? ''}|${to ?? ''}`;
  const [seen, setSeen] = useState(extKey);
  const [lo, setLo] = useState(toIndex(from) ?? 0);
  const [hi, setHi] = useState(toIndex(to) ?? days);
  if (extKey !== seen) {
    setSeen(extKey);
    setLo(toIndex(from) ?? 0);
    setHi(toIndex(to) ?? days);
  }

  const dateAt = (i: number) => new Date(today.getTime() + i * DAY);
  const commit = (l = lo, h = hi) => onChange(l === 0 ? undefined : iso(dateAt(l)), h === days ? undefined : iso(dateAt(h)));
  const pct = (i: number) => (i / days) * 100;
  const ticks = Array.from({ length: 12 }, (_, i) => {
    const d = new Date(today.getFullYear(), today.getMonth() + i + 1, 1);
    return { i: Math.round((d.getTime() - today.getTime()) / DAY), name: monthLabel.format(d).replace('.', '') };
  }).filter((t) => t.i < days);

  return (
    <div className="flex flex-col gap-1.5">
      <div className="tabular flex justify-between text-xs font-semibold">
        <span>{lo === 0 ? 'od dziś' : label.format(dateAt(lo))}</span>
        <span>{hi === days ? 'bez limitu' : label.format(dateAt(hi))}</span>
      </div>
      <div className="relative h-6">
        <div className="absolute inset-x-0 top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-secondary" />
        <div
          className="absolute top-1/2 h-1.5 -translate-y-1/2 rounded-full bg-primary"
          style={{ left: `${pct(lo)}%`, width: `${pct(hi - lo)}%` }}
        />
        {(['lo', 'hi'] as const).map((which) => (
          <input
            key={which}
            type="range"
            min={0}
            max={days}
            step={1}
            value={which === 'lo' ? lo : hi}
            aria-label={which === 'lo' ? 'Najwcześniejszy wylot' : 'Najpóźniejszy wylot'}
            aria-valuetext={which === 'lo' ? label.format(dateAt(lo)) : label.format(dateAt(hi))}
            onChange={(e) => {
              const v = Number(e.target.value);
              if (which === 'lo') setLo(Math.min(v, hi - 1));
              else setHi(Math.max(v, lo + 1));
            }}
            onPointerUp={() => commit()}
            onKeyUp={() => commit()}
            onBlur={() => commit()}
            className={cn(
              'pointer-events-none absolute inset-0 h-6 w-full appearance-none bg-transparent',
              '[&::-webkit-slider-thumb]:pointer-events-auto [&::-webkit-slider-thumb]:size-5 [&::-webkit-slider-thumb]:cursor-grab [&::-webkit-slider-thumb]:appearance-none [&::-webkit-slider-thumb]:rounded-full [&::-webkit-slider-thumb]:border-2 [&::-webkit-slider-thumb]:border-primary [&::-webkit-slider-thumb]:bg-card [&::-webkit-slider-thumb]:shadow',
              '[&::-moz-range-thumb]:pointer-events-auto [&::-moz-range-thumb]:size-5 [&::-moz-range-thumb]:cursor-grab [&::-moz-range-thumb]:rounded-full [&::-moz-range-thumb]:border-2 [&::-moz-range-thumb]:border-primary [&::-moz-range-thumb]:bg-card',
              'focus-visible:outline-none [&:focus-visible::-webkit-slider-thumb]:ring-[3px] [&:focus-visible::-webkit-slider-thumb]:ring-ring/50',
              which === 'lo' && lo > days - 10 && 'z-10',
            )}
          />
        ))}
      </div>
      <div className="relative h-3 text-[10px] text-muted-foreground" aria-hidden="true">
        {ticks.map((t, n) =>
          n % 2 === 0 ? (
            <span key={t.i} className="absolute -translate-x-1/2" style={{ left: `${pct(t.i)}%` }}>
              {t.name}
            </span>
          ) : null,
        )}
      </div>
    </div>
  );
}
