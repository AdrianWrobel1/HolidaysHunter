'use client';

import { useState } from 'react';

import { formatPrice } from '@/lib/format';
import type { PriceHistoryResponse } from '@/types/api';

const W = 640;
const H = 200;
const PAD_L = 8;
const PAD_R = 8;
const PAD_T = 14;
const PAD_B = 22;
const dateFmt = new Intl.DateTimeFormat('pl-PL', { day: 'numeric', month: 'short' });

interface Props {
  history: PriceHistoryResponse[];
  /** Zwykła cena (mediana podobnych ofert) jako przerywana linia odniesienia. */
  usual?: number | null;
  /** Do kiedy rysować ostatnią cenę (ostatnie sprawdzenie). */
  lastSeen?: string | null;
}

/** Schodkowy wykres ceny za osobę w czasie, z linią "zwykle" i podglądem punktu. */
export function PriceHistoryChart({ history, usual, lastSeen }: Props) {
  const [hover, setHover] = useState<number | null>(null);
  const points = [...history]
    .sort((a, b) => a.recorded_at.localeCompare(b.recorded_at))
    .map((h) => ({ t: new Date(h.recorded_at).getTime(), p: Number(h.price_per_person) }));

  if (points.length < 1) {
    return <p className="text-sm text-muted-foreground">Brak zapisanych cen. Cena jest śledzona od pierwszego importu.</p>;
  }

  const t0 = points[0].t;
  const end = Math.max(points[points.length - 1].t, lastSeen ? new Date(lastSeen).getTime() : 0);
  const t1 = end > t0 ? end : t0 + 24 * 3600_000;
  const prices = points.map((x) => x.p);
  const lo = Math.min(...prices, usual ?? Infinity);
  const hi = Math.max(...prices, usual ?? -Infinity);
  const pad = (hi - lo) * 0.12 || hi * 0.05 || 1;
  const yLo = lo - pad;
  const yHi = hi + pad;
  const x = (t: number) => PAD_L + ((t - t0) / (t1 - t0)) * (W - PAD_L - PAD_R);
  const y = (p: number) => PAD_T + (1 - (p - yLo) / (yHi - yLo)) * (H - PAD_T - PAD_B);

  let d = `M${x(points[0].t)},${y(points[0].p)}`;
  for (let i = 1; i < points.length; i++) d += ` H${x(points[i].t)} V${y(points[i].p)}`;
  d += ` H${x(t1)}`;
  const area = `${d} V${H - PAD_B} H${x(t0)} Z`;

  const first = points[0];
  const last = points[points.length - 1];
  const minP = Math.min(...prices);
  const label = `Cena za osobę: ${formatPrice(first.p)} na początku, teraz ${formatPrice(last.p)}, najniżej ${formatPrice(minP)} (${points.length} zmian ceny)${usual ? `, zwykle ${formatPrice(usual)}` : ''}`;
  const h = hover !== null ? points[hover] : null;

  return (
    <figure className="flex flex-col gap-2">
      <div className="relative">
        <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full text-primary" role="img" aria-label={label} onMouseLeave={() => setHover(null)}>
          <defs>
            <linearGradient id="hh-price-fill" x1="0" x2="0" y1="0" y2="1">
              <stop offset="0%" stopColor="currentColor" stopOpacity="0.18" />
              <stop offset="100%" stopColor="currentColor" stopOpacity="0" />
            </linearGradient>
          </defs>
          <line x1={PAD_L} x2={W - PAD_R} y1={H - PAD_B} y2={H - PAD_B} className="stroke-border" />
          {usual ? (
            <g>
              <line x1={PAD_L} x2={W - PAD_R} y1={y(usual)} y2={y(usual)} className="stroke-muted-foreground" strokeDasharray="5 5" strokeWidth="1.2" />
              <text x={W - PAD_R} y={y(usual) - 5} textAnchor="end" className="fill-muted-foreground text-[11px]">
                zwykle {formatPrice(usual)}
              </text>
            </g>
          ) : null}
          <path d={area} fill="url(#hh-price-fill)" />
          <path d={d} fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round" />
          {points.map((pt, i) => (
            <g key={pt.t}>
              <circle cx={x(pt.t)} cy={y(pt.p)} r={hover === i ? 5 : i === points.length - 1 ? 4 : 2.5} fill="currentColor" />
              <rect
                x={x(pt.t) - 12}
                y={0}
                width={24}
                height={H}
                fill="transparent"
                onMouseEnter={() => setHover(i)}
                onFocus={() => setHover(i)}
                tabIndex={0}
                aria-label={`${dateFmt.format(pt.t)}: ${formatPrice(pt.p)}`}
              />
            </g>
          ))}
          <text x={PAD_L} y={H - 6} className="fill-muted-foreground text-[11px]">
            {dateFmt.format(t0)}
          </text>
          <text x={W - PAD_R} y={H - 6} textAnchor="end" className="fill-muted-foreground text-[11px]">
            {dateFmt.format(t1)}
          </text>
        </svg>
        {h && (
          <div
            className="tabular pointer-events-none absolute -translate-x-1/2 -translate-y-full rounded-md bg-foreground px-2 py-1 text-[11px] font-semibold text-background shadow"
            style={{ left: `${(x(h.t) / W) * 100}%`, top: `${(y(h.p) / H) * 100}%` }}
          >
            {dateFmt.format(h.t)} · {formatPrice(h.p)}
          </div>
        )}
      </div>
      <figcaption className="tabular flex flex-wrap justify-between gap-x-4 text-xs text-muted-foreground">
        <span>Na początku {formatPrice(first.p)}</span>
        <span>Najniżej {formatPrice(minP)}</span>
        <span className="font-semibold text-foreground">Teraz {formatPrice(last.p)}</span>
      </figcaption>
      {points.length < 2 && <p className="text-xs text-muted-foreground">Cena nie zmieniła się od pierwszego sprawdzenia.</p>}
    </figure>
  );
}
