'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { ArrowDown, BadgePercent, Plus, RotateCcw, Siren, Trophy } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { fetchAlerts, markAlertRead, markAllAlertsRead } from '@/lib/api';
import { formatAgo, formatPrice } from '@/lib/format';
import { cn } from '@/lib/utils';
import type { AlertEvent } from '@/types/api';

const ICONS: Record<string, typeof Plus> = {
  price_drop: ArrowDown,
  lowest_price: Trophy,
  high_score: BadgePercent,
  reappeared: RotateCcw,
  new_match: Plus,
  price_error: Siren,
};

function priceLine(a: AlertEvent): string | null {
  const m = a.metadata_json ?? {};
  const prev = Number(m.previous_price);
  const cur = Number(m.current_price);
  if (!cur) return null;
  if (prev && prev !== cur) return `${formatPrice(prev)} → ${formatPrice(cur)} / os.`;
  return `${formatPrice(cur)} / os.`;
}

export function AlertsList() {
  const qc = useQueryClient();
  // Nieprzeczytane osobno, żeby starsze nieprzeczytane nie ginęły poza pierwszą stroną najnowszych.
  const alerts = useQuery({
    queryKey: ['alerts'],
    queryFn: async () => {
      const [unread, latest] = await Promise.all([fetchAlerts(true), fetchAlerts(false)]);
      const seen = new Set(unread.alerts.map((a) => a.id));
      return [...unread.alerts, ...latest.alerts.filter((a) => !seen.has(a.id))];
    },
  });
  const invalidate = () => qc.invalidateQueries({ queryKey: ['alerts'] });
  const readOne = useMutation({ mutationFn: markAlertRead, onSuccess: invalidate });
  const readAll = useMutation({ mutationFn: markAllAlertsRead, onSuccess: invalidate });

  const list = alerts.data ?? [];
  const unread = list.filter((a) => !a.is_read).length;

  return (
    <section className="flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <h2 className="text-[15px] font-semibold">Nowe dla Ciebie</h2>
        {unread > 0 && (
          <Button variant="link" size="sm" className="px-0" onClick={() => readAll.mutate()}>
            Oznacz jako przeczytane
          </Button>
        )}
      </div>

      {alerts.isPending ? (
        <div className="h-40 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />
      ) : alerts.isError ? (
        <p role="alert" className="rounded-2xl border border-border bg-card p-4 text-sm text-muted-foreground">
          Nie udało się pobrać powiadomień.
        </p>
      ) : list.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-input bg-card p-4 text-sm text-muted-foreground">
          Na razie nic nowego. Gdy cena obserwowanej oferty spadnie albo pojawi się okazja pasująca do zapisanego wyszukiwania, zobaczysz to tutaj.
        </p>
      ) : (
        <ul className="overflow-hidden rounded-2xl border border-border bg-card">
          {list.map((a) => {
            const Icon = ICONS[a.alert_type] ?? Plus;
            const good = a.alert_type === 'price_drop' || a.alert_type === 'lowest_price';
            const price = priceLine(a);
            const profile = a.metadata_json?.profile_name as string | undefined;
            return (
              <li key={a.id} className="border-b border-border last:border-0">
                <Link
                  href={`/oferta/${a.offer_id}`}
                  onClick={() => !a.is_read && readOne.mutate(a.id)}
                  className="flex gap-3 px-3.5 py-3"
                >
                  <span
                    className={cn(
                      'flex size-8 flex-none items-center justify-center rounded-full',
                      good ? 'bg-deal text-deal-foreground' : 'bg-secondary text-foreground/80',
                    )}
                    aria-hidden="true"
                  >
                    <Icon className="size-4" />
                  </span>
                  <span className="flex min-w-0 flex-1 flex-col gap-0.5">
                    <span className={cn('text-sm', a.is_read ? 'font-medium' : 'font-semibold')}>{a.message}</span>
                    {price && <span className="tabular text-[13px] text-foreground/80">{price}</span>}
                    <span className="text-xs text-muted-foreground">
                      {[profile, formatAgo(a.triggered_at)].filter(Boolean).join(' · ')}
                    </span>
                  </span>
                  {!a.is_read && <span className="mt-1.5 size-2 flex-none rounded-full bg-notice" aria-label="Nieprzeczytane" />}
                </Link>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
