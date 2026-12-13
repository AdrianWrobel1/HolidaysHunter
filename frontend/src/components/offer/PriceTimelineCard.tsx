'use client';

import { useQuery } from '@tanstack/react-query';
import { Clock, Hourglass, ShoppingCart, TriangleAlert } from 'lucide-react';

import { Card } from '@/components/ui/card';
import { fetchBestTime } from '@/lib/api';
import { buyDecision, type BuyVerdict } from '@/lib/buyDecision';
import { cn } from '@/lib/utils';
import type { PriceAge } from '@/lib/value';
import type { OfferDetailResponse } from '@/types/api';
import { PriceHistoryChart } from './PriceHistoryChart';

const STYLE: Record<BuyVerdict, { cls: string; icon: typeof Clock }> = {
  buy: { cls: 'bg-deal text-deal-foreground', icon: ShoppingCart },
  wait: { cls: 'bg-notice/12 text-notice', icon: Hourglass },
  check: { cls: 'bg-notice/12 text-notice', icon: TriangleAlert },
  neutral: { cls: 'bg-secondary text-foreground', icon: Clock },
};

/** Wykres ceny w czasie + werdykt „kup teraz albo czekaj”. */
export function PriceTimelineCard({ offer, age, threshold }: { offer: OfferDetailResponse; age: PriceAge | null; threshold: number }) {
  // ten sam klucz co karta „kiedy tanieje”, więc jedno zapytanie
  const best = useQuery({
    queryKey: ['best-time', offer.country, offer.adults, offer.meal_type, offer.departure_date],
    queryFn: () =>
      fetchBestTime({
        country: offer.country,
        adults: offer.adults,
        meal_type: offer.meal_type,
        departure_date: offer.departure_date,
        month: Number(offer.departure_date.slice(5, 7)),
      }),
    staleTime: 30 * 60_000,
  });
  const decision = buyDecision(offer.value, age, best.data?.recommendation, threshold);
  const s = STYLE[decision.verdict];

  return (
    <Card className="flex flex-col gap-4 p-4 lg:p-5">
      <div className="flex items-baseline justify-between gap-3">
        <h2 className="text-[15px] font-semibold lg:text-base">Cena w czasie: kupić teraz czy czekać?</h2>
        <span className="text-xs text-muted-foreground">śledzona od {new Date(offer.first_seen_at).toLocaleDateString('pl-PL')}</span>
      </div>
      <div className={cn('flex items-start gap-3 rounded-xl px-3.5 py-3', s.cls)}>
        <s.icon className="mt-0.5 size-5 flex-none" aria-hidden="true" />
        <div className="flex flex-col gap-1">
          <p className="text-base font-bold">{best.isPending && decision.verdict !== 'check' ? 'Sprawdzam…' : decision.title}</p>
          <ul className="flex flex-col gap-0.5 text-[13px] opacity-90">
            {decision.reasons.map((r) => (
              <li key={r}>{r}</li>
            ))}
          </ul>
        </div>
      </div>
      <PriceHistoryChart history={offer.price_history} usual={offer.value?.usual_pp} lastSeen={offer.last_seen_at} />
    </Card>
  );
}
