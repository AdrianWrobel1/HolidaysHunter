import { formatPrice } from '@/lib/format';
import type { SimilarComparison } from '@/lib/dealAnalysis';

/** Pasek: gdzie leży cena tej oferty między najtańszą a najdroższą podobną; kreska = mediana. */
export function PriceComparisonBar({ price, cmp }: { price: number; cmp: SimilarComparison }) {
  const span = cmp.max - cmp.min || 1;
  const pos = (v: number) => `${Math.min(100, Math.max(0, ((v - cmp.min) / span) * 100))}%`;

  return (
    <div className="flex flex-col gap-1.5">
      <div className="relative h-2 rounded-full bg-secondary" aria-hidden="true">
        <div className="absolute -top-1 h-4 w-0.5 bg-muted-foreground" style={{ left: pos(cmp.median) }} />
        <div
          className="absolute -top-[5px] size-[18px] -translate-x-1/2 rounded-full border-[3px] border-card bg-primary"
          style={{ left: pos(price) }}
        />
      </div>
      <div className="tabular flex justify-between text-xs text-muted-foreground">
        <span>{formatPrice(cmp.min)}</span>
        <span>mediana {formatPrice(cmp.median)}</span>
        <span>{formatPrice(cmp.max)}</span>
      </div>
    </div>
  );
}
