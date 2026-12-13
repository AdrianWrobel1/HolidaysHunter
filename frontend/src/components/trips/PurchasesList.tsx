'use client';

import { useQuery } from '@tanstack/react-query';
import Link from 'next/link';
import { ShieldCheck } from 'lucide-react';

import { fetchPurchases, zl } from '@/lib/trips';
import { cn } from '@/lib/utils';

const d = (s: string | null) => (s ? new Date(s).toLocaleDateString('pl-PL', { day: 'numeric', month: 'short', year: 'numeric' }) : '');

/** Kupione wycieczki: cena zapłacona kontra cena teraz. */
export function PurchasesList() {
  const q = useQuery({ queryKey: ['purchases'], queryFn: fetchPurchases });
  if (q.isPending || q.isError || !q.data?.length) {
    // pusta sekcja nie zabiera miejsca; „Kupiłem” jest na stronie oferty
    return null;
  }
  return (
    <section className="flex flex-col gap-2">
      <div className="flex items-baseline justify-between gap-2">
        <h2 className="text-[15px] font-semibold">Kupione (pilnuję ceny)</h2>
        <Link href="/wyjazdy" className="text-sm font-medium text-primary hover:underline">
          Odliczanie i lista przed wyjazdem
        </Link>
      </div>
      <ul className="flex flex-col gap-2">
        {q.data.map((p) => (
          <li key={p.offer_id}>
            <Link href={`/oferta/${p.offer_id}`} className="flex items-center gap-3 rounded-2xl border border-border bg-card p-3 hover:bg-secondary">
              <ShieldCheck className={cn('size-6 flex-none', p.saving_total > 0 ? 'text-primary' : 'text-muted-foreground')} aria-hidden="true" />
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate text-[15px] font-semibold">{p.hotel_name}</span>
                <span className="truncate text-xs text-muted-foreground">
                  {d(p.departure_date)} · {p.duration_nights} nocy · {p.departure_city}
                  {p.booking_ref ? ` · rez. ${p.booking_ref}` : ''}
                </span>
              </span>
              <span className="tabular flex-none text-right text-sm">
                <span className="block">zapłacone {zl(p.paid_pp)}</span>
                {p.saving_total > 0 ? (
                  <span className="block font-semibold text-primary">odzyskaj ok. {zl(p.saving_total)}</span>
                ) : (
                  <span className="block text-xs text-muted-foreground">{p.best_now_pp !== null ? `teraz ${zl(p.best_now_pp)}` : 'niedostępna'}</span>
                )}
              </span>
            </Link>
          </li>
        ))}
      </ul>
    </section>
  );
}
