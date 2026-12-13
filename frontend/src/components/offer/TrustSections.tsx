'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { AlertTriangle, CircleCheck, CircleHelp, CircleX, RefreshCw } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { fetchOfferChanges, fetchPlanB, verifyOffer } from '@/lib/api';
import { formatAgo, formatPrice, providerLabel, providerLocative } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { OfferResponse, PlanBItem, PriceCheck, PriceCheckStatus } from '@/types/api';

const STATUS_STYLE: Record<PriceCheckStatus, { icon: typeof CircleCheck; className: string }> = {
  confirmed: { icon: CircleCheck, className: 'text-value' },
  changed: { icon: AlertTriangle, className: 'text-notice' },
  gone: { icon: CircleX, className: 'text-notice' },
  unverifiable: { icon: CircleHelp, className: 'text-muted-foreground' },
};

function statusText(check: PriceCheck, provider: string): string {
  const ago = formatAgo(check.checked_at);
  switch (check.status) {
    case 'confirmed':
      return `Cena potwierdzona w ${providerLocative(provider)} ${ago}`;
    case 'changed':
      return `Biuro pokazało inne dane (${ago})`;
    case 'gone':
      return `Oferta zniknęła u biura (${ago})`;
    default:
      return `Nie udało się sprawdzić ceny (${ago})`;
  }
}

/** Status ceny u biura + przycisk „Sprawdź cenę teraz”. */
export function PriceCheckBox({ offer, className }: { offer: OfferResponse; className?: string }) {
  const qc = useQueryClient();
  const verify = useMutation({
    mutationFn: () => verifyOffer(offer.id),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['offer', offer.id] });
      qc.invalidateQueries({ queryKey: ['offer-changes', offer.id] });
      qc.invalidateQueries({ queryKey: ['plan-b', offer.id] });
      qc.invalidateQueries({ queryKey: ['watchlist'] });
    },
  });
  const check = verify.data?.check ?? offer.price_check_details ?? null;
  const style = check ? STATUS_STYLE[check.status] : null;
  const Icon = style?.icon;

  return (
    <div className={cn('flex flex-col gap-1.5 rounded-xl border border-border px-3 py-2.5', className)}>
      {check && Icon ? (
        <div className={cn('flex items-start gap-2 text-[13px] font-semibold', style.className)}>
          <Icon className="mt-0.5 size-4 flex-none" aria-hidden="true" />
          <span>{statusText(check, offer.provider)}</span>
        </div>
      ) : (
        <p className="text-[13px] text-muted-foreground">Ta cena nie była jeszcze sprawdzana ponownie u biura.</p>
      )}
      {check?.status === 'changed' && check.old_price !== null && check.new_price !== null && check.old_price !== check.new_price && (
        <p className="tabular text-xs text-foreground/80">
          Było {formatPrice(check.old_price)}/os., teraz {formatPrice(check.new_price)}/os.
        </p>
      )}
      {check?.changes?.map((c) => (
        <p key={c.field} className="text-xs text-foreground/80">
          {c.label}: <s className="text-muted-foreground">{c.from}</s> → <b>{c.to}</b>
        </p>
      ))}
      {check?.note && check.status !== 'changed' && <p className="text-xs text-muted-foreground">{check.note}</p>}
      <Button
        variant="outline"
        size="sm"
        className="mt-0.5 w-fit"
        onClick={() => verify.mutate()}
        disabled={verify.isPending}
        title={`Pobiera aktualne wyniki z ${providerLabel(offer.provider)}. Może potrwać kilkanaście sekund.`}
      >
        <RefreshCw className={cn(verify.isPending && 'animate-spin')} aria-hidden="true" />
        {verify.isPending ? 'Sprawdzam u biura…' : 'Sprawdź cenę teraz'}
      </Button>
      {verify.isError && (
        <p role="alert" className="text-xs text-notice">
          Nie udało się sprawdzić: {(verify.error as Error).message}
        </p>
      )}
      <p className="text-[11px] leading-snug text-muted-foreground">
        Sprawdzamy wyniki wyszukiwania biura. Przy rezerwacji biuro może jeszcze doliczyć opłaty.
      </p>
    </div>
  );
}

/** Historia zmian warunków: pokój, wyżywienie, daty, godziny lotów. */
export function ConditionChangesCard({ offerId }: { offerId: string }) {
  const changes = useQuery({ queryKey: ['offer-changes', offerId], queryFn: () => fetchOfferChanges(offerId) });
  if (!changes.data || changes.data.length === 0) return null;
  return (
    <Card className="flex flex-col gap-2 border-notice/40 p-4 lg:p-5">
      <h2 className="flex items-center gap-2 text-[15px] font-semibold lg:text-base">
        <AlertTriangle className="size-4 text-notice" aria-hidden="true" />
        Biuro zmieniło warunki tej oferty
      </h2>
      <ul className="flex flex-col gap-2 text-sm">
        {changes.data.map((ev) => (
          <li key={ev.at} className="flex flex-col gap-0.5">
            <span className="text-xs text-muted-foreground">{formatAgo(ev.at)}</span>
            {ev.changes.map((c) => (
              <span key={c.field}>
                {c.label}: <s className="text-muted-foreground">{c.from}</s> → <b>{c.to}</b>
              </span>
            ))}
          </li>
        ))}
      </ul>
      <p className="text-xs text-muted-foreground">Zmiana warunków to nie spadek ceny: porównujemy ceny tylko w obrębie tych samych warunków.</p>
    </Card>
  );
}

function PlanBRow({ item }: { item: PlanBItem }) {
  return (
    <Link
      href={`/oferta/${item.id}`}
      className="tabular flex items-center justify-between gap-3 rounded-2xl border border-border bg-card px-3.5 py-3 text-sm hover:bg-secondary"
    >
      <span className="min-w-0">
        <span className="block truncate font-semibold">
          {item.hotel_name} {item.hotel_stars ? `${item.hotel_stars}★` : ''}
        </span>
        <span className="block text-xs text-muted-foreground">{item.why}</span>
      </span>
      <span className="flex-none font-semibold">{formatPrice(item.price_per_person)}</span>
    </Link>
  );
}

/** Plan B dla oferty, która zniknęła: ten sam hotel w innym terminie, potem podobne hotele. */
export function PlanBCard({ offerId, enabled = true }: { offerId: string; enabled?: boolean }) {
  const plan = useQuery({ queryKey: ['plan-b', offerId], queryFn: () => fetchPlanB(offerId), enabled });
  if (!enabled) return null;
  if (plan.isPending) return <div className="h-24 animate-pulse rounded-2xl border border-border bg-card" aria-label="Szukam planu B" />;
  if (!plan.data) return null;
  const { same_hotel, similar } = plan.data;
  return (
    <Card className="flex flex-col gap-3 p-4 lg:p-5">
      <h2 className="text-[15px] font-semibold lg:text-base">Plan B: ta oferta zniknęła, zobacz najbliższe zamienniki</h2>
      {same_hotel.length === 0 && similar.length === 0 && (
        <p className="text-sm text-muted-foreground">Nie mamy teraz nic podobnego. Jeśli oferta wróci, damy znać.</p>
      )}
      {same_hotel.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Ten sam hotel</h3>
          {same_hotel.map((it) => (
            <PlanBRow key={it.id} item={it} />
          ))}
        </section>
      )}
      {similar.length > 0 && (
        <section className="flex flex-col gap-2">
          <h3 className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Podobne hotele</h3>
          {similar.map((it) => (
            <PlanBRow key={it.id} item={it} />
          ))}
        </section>
      )}
    </Card>
  );
}
