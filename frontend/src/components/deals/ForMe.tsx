'use client';

import type { UseQueryResult } from '@tanstack/react-query';
import Link from 'next/link';
import { Settings2, Sparkles } from 'lucide-react';

import { OfferListCard, OfferListCardSkeleton } from '@/components/offers/OfferListCard';
import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { formatNights, formatPeople, formatPrice } from '@/lib/format';
import type { useUserPreferences } from '@/lib/value';
import type { ForMeResponse, UserPreferences } from '@/types/api';

const dm = new Intl.DateTimeFormat('pl-PL', { day: 'numeric', month: 'short' });
const d = (s: string | null) => (s ? dm.format(new Date(s)).replace('.', '') : '…');

export function prefsSummary(p: UserPreferences): string[] {
  return [
    p.home_airports.length ? `z ${p.home_airports.join(', ')}` : 'z każdego lotniska',
    p.budget_pp_max ? `do ${formatPrice(p.budget_pp_max)}/os.` : 'bez limitu ceny',
    p.budget_total_max ? `całość do ${formatPrice(p.budget_total_max)}` : '',
    p.date_from || p.date_to ? `${d(p.date_from)} – ${d(p.date_to)}` : 'dowolny termin',
    p.nights_min && p.nights_max ? `${p.nights_min}–${p.nights_max} nocy` : p.nights_min ? `od ${formatNights(p.nights_min)}` : '',
    formatPeople(p.adults, p.children),
    p.countries.length ? p.countries.join(', ') : '',
  ].filter(Boolean);
}

/** „Okazje dla Ciebie”: tylko oferty pasujące do kreatora i tańsze niż zwykle o próg. */
export function ForMe({ user, q }: { user: ReturnType<typeof useUserPreferences>; q: UseQueryResult<ForMeResponse> }) {
  const p = user.prefs;

  if (!user.loaded && !user.isError) return <div className="h-40 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />;

  if (!p.onboarded) {
    return (
      <div className="flex flex-col items-start gap-3 rounded-2xl border border-border bg-card p-6">
        <Sparkles className="size-6 text-value" aria-hidden="true" />
        <h2 className="text-lg font-bold">Powiedz, czego szukasz, a pokażę tylko prawdziwe okazje</h2>
        <p className="max-w-xl text-sm text-muted-foreground">
          Kilka pytań: skąd lecisz, budżet, terminy, z kim i od ilu procent to okazja. Potem ta zakładka pokaże wyłącznie oferty, które do tego pasują i są wyraźnie tańsze niż
          zwykle. Pełna lista zostaje w „Szukaj”.
        </p>
        <Button asChild>
          <Link href="/start">Uruchom kreator</Link>
        </Button>
      </div>
    );
  }

  // Profil: "unikam lotów w nocy" chowa nocne wyloty i powroty
  const NIGHT = ['night_flight', 'night_return'];
  const all = q.data?.offers ?? [];
  const offers = p.flights?.avoid_night_flights ? all.filter(({ offer }) => !(offer.warnings ?? []).some((w) => NIGHT.includes(w.code))) : all;
  const hiddenNight = all.length - offers.length;
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
        <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
          <span className="font-semibold">Twoje ustawienia:</span>
          <span className="text-muted-foreground">{prefsSummary(p).join(' · ')}</span>
          <Button asChild variant="link" size="sm" className="h-auto px-0">
            <Link href="/start">
              <Settings2 aria-hidden="true" />
              Zmień
            </Link>
          </Button>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          <span className="mr-1 text-xs font-semibold text-muted-foreground">Pokaż od</span>
          {[10, 15, 20, 30].map((v) => (
            <Chip
              key={v}
              className="h-8 px-2.5 text-xs"
              selected={p.min_value_pct === v}
              disabled={user.save.isPending}
              onClick={() => user.save.mutate({ ...p, min_value_pct: v })}
            >
              −{v}% taniej
            </Chip>
          ))}
        </div>
      </div>

      <p className="text-sm text-muted-foreground" aria-live="polite">
        {q.isPending
          ? 'Szukam…'
          : q.data
            ? `${offers.length} ${offers.length === 1 ? 'okazja' : 'okazji'} co najmniej ${p.min_value_pct}% taniej niż zwykle, z ${q.data.matching_total} ofert pasujących do ustawień. Ceny starsze niż ${p.max_price_age_hours} godz. pomijamy.${hiddenNight ? ` Ukryto ${hiddenNight} z nocnym lotem (Profil).` : ''}`
            : ''}
      </p>

      {q.isError ? (
        <div role="alert" className="rounded-2xl border border-border bg-card p-5 text-sm">
          Nie udało się pobrać okazji. Sprawdź, czy serwer działa.
        </div>
      ) : q.isPending ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {Array.from({ length: 6 }, (_, i) => (
            <OfferListCardSkeleton key={i} grid />
          ))}
        </div>
      ) : offers.length === 0 ? (
        <div className="rounded-2xl border border-dashed border-input bg-card p-5 text-sm text-muted-foreground">
          {q.data && q.data.matching_total > 0
            ? `${q.data.matching_total} ofert pasuje do Twoich ustawień, ale żadna nie jest teraz o ${p.min_value_pct}% tańsza niż zwykle. Obniż próg albo poczekaj na kolejny import.`
            : 'Żadna aktualna oferta nie pasuje do Twoich ustawień. Poszerz terminy, budżet albo lotniska w kreatorze.'}
        </div>
      ) : (
        <ul className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3 2xl:grid-cols-4">
          {offers.map(({ offer, reasons }) => (
            <li key={offer.id}>
              <OfferListCard offer={offer} variant="grid" reasons={reasons} />
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
