import { formatPrice } from '@/lib/format';
import type { PriceHistoryResponse } from '@/types/api';

const W = 320;
const H = 120;
const PAD = 8;
const dateFmt = new Intl.DateTimeFormat('pl-PL', { day: 'numeric', month: 'short' });

/** Schodkowy wykres ceny za osobę (cena obowiązuje do następnego sprawdzenia). */
export function PriceHistoryChart({ history }: { history: PriceHistoryResponse[] }) {
  const points = [...history]
    .sort((a, b) => a.recorded_at.localeCompare(b.recorded_at))
    .map((h) => ({ t: new Date(h.recorded_at).getTime(), p: Number(h.price_per_person) }));

  if (points.length < 2) {
    return <p className="text-sm text-muted-foreground">Za mało sprawdzeń, żeby pokazać wykres. Cena jest śledzona od pierwszego importu.</p>;
  }

  const t0 = points[0].t;
  const t1 = points[points.length - 1].t || t0 + 1;
  const prices = points.map((x) => x.p);
  const lo = Math.min(...prices);
  const hi = Math.max(...prices);
  const span = hi - lo || 1;
  const x = (t: number) => PAD + ((t - t0) / (t1 - t0 || 1)) * (W - 2 * PAD);
  const y = (p: number) => PAD + (1 - (p - lo) / span) * (H - 2 * PAD);

  let d = `M${x(points[0].t)},${y(points[0].p)}`;
  for (let i = 1; i < points.length; i++) d += ` H${x(points[i].t)} V${y(points[i].p)}`;

  const first = points[0];
  const last = points[points.length - 1];
  const label = `Cena zmieniła się z ${formatPrice(first.p)} na ${formatPrice(last.p)} (${points.length} sprawdzeń)`;

  return (
    <figure className="flex flex-col gap-2">
      <svg viewBox={`0 0 ${W} ${H}`} className="h-auto w-full text-primary" role="img" aria-label={label}>
        <line x1="0" x2={W} y1={H - PAD} y2={H - PAD} className="stroke-border" />
        <path d={d} fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinejoin="round" />
        <circle cx={x(last.t)} cy={y(last.p)} r="4" fill="currentColor" />
      </svg>
      <figcaption className="tabular flex justify-between text-xs text-muted-foreground">
        <span>
          {dateFmt.format(first.t)} · {formatPrice(first.p)}
        </span>
        <span>
          {dateFmt.format(last.t)} · {formatPrice(last.p)}
        </span>
      </figcaption>
    </figure>
  );
}
