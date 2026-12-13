'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';
import { Bell, BellOff, CircleHelp, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { deleteTravelProfile, fetchOffers, fetchTravelProfiles, fetchWhyNoAlert, updateTravelProfile } from '@/lib/api';
import { formatAgo, formatPrice } from '@/lib/format';
import { profileToFilters } from '@/lib/profiles';
import { serializeFilters, summarize, toQueryParams } from '@/lib/searchParams';
import { cn } from '@/lib/utils';
import type { TravelProfile } from '@/types/api';

/** „Dlaczego nie ma alertu?”: gdzie oferty odpadają w drodze do powiadomienia. */
function WhyNoAlertPanel({ profileId }: { profileId: string }) {
  const why = useQuery({ queryKey: ['why-no-alert', profileId], queryFn: () => fetchWhyNoAlert(profileId) });
  if (why.isPending) return <p className="text-xs text-muted-foreground">Sprawdzam…</p>;
  if (why.isError || !why.data) return <p className="text-xs text-notice">Nie udało się sprawdzić.</p>;
  const d = why.data;
  return (
    <div className="flex flex-col gap-2 rounded-xl bg-secondary/60 p-3 text-xs">
      <p className="text-[13px] font-semibold">{d.verdict}</p>
      <ol className="tabular flex flex-col gap-0.5">
        {d.steps.map((s) => (
          <li key={s.key} className={cn('flex justify-between gap-3', s.count === 0 && 'text-notice')}>
            <span>{s.label}</span>
            <b>{s.count}</b>
          </li>
        ))}
      </ol>
      {d.blockers.length > 0 && (
        <p>
          Najbardziej zawęża:{' '}
          {d.blockers.map((b) => `${b.filter} (bez niego +${b.extra_offers})`).join(', ')}
        </p>
      )}
      {d.held_reasons.length > 0 && (
        <p>Wstrzymane przy kontroli ceny: {d.held_reasons.map((r) => `${r.reason} (${r.count})`).join(', ')}</p>
      )}
      {d.near_misses.length > 0 && (
        <div className="flex flex-col gap-0.5">
          <span className="text-muted-foreground">Najbliżej progu:</span>
          {d.near_misses.map((m) => (
            <Link key={m.id} href={`/oferta/${m.id}`} className="tabular hover:underline">
              {m.hotel_name}, {new Date(m.departure_date).toLocaleDateString('pl-PL', { day: 'numeric', month: 'short' })}, {formatPrice(m.price_per_person)}/os. · {m.deal_score}/100
              {m.missing_points ? ` (brakuje ${m.missing_points} pkt)` : ''}
            </Link>
          ))}
        </div>
      )}
      <p className="text-muted-foreground">
        {d.last_alert_at ? `Ostatni alert: ${formatAgo(d.last_alert_at)}.` : 'To wyszukiwanie nie wysłało jeszcze żadnego alertu.'}
      </p>
    </div>
  );
}

function ProfileCard({ profile }: { profile: TravelProfile }) {
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
  const [showWhy, setShowWhy] = useState(false);
  const filters = profileToFilters(profile);
  const { details } = summarize(filters);
  const href = `/?${serializeFilters(filters)}`;

  // Ile ofert pasuje teraz i od jakiej ceny (1 oferta, sortowanie po cenie).
  const stats = useQuery({
    queryKey: ['profile-stats', profile.id, filters],
    queryFn: () => fetchOffers({ ...toQueryParams(filters), page_size: 1 }),
  });
  const refresh = () => qc.invalidateQueries({ queryKey: ['profiles'] });
  const toggle = useMutation({
    mutationFn: () => updateTravelProfile(profile.id, { is_active: !profile.is_active }),
    onSuccess: refresh,
  });
  const remove = useMutation({ mutationFn: () => deleteTravelProfile(profile.id), onSuccess: refresh });
  const policy = useMutation({
    mutationFn: (notification_policy: string) => updateTravelProfile(profile.id, { notification_policy }),
    onSuccess: refresh,
  });

  const valueMin = useMutation({
    mutationFn: (v: number | null) => updateTravelProfile(profile.id, { min_value_pct: v }),
    onSuccess: refresh,
  });
  const deals = useQuery({
    queryKey: ['profile-deals', profile.id, filters],
    queryFn: () => fetchOffers({ ...toQueryParams(filters), value_min: filters.valueMin ?? 10, fresh_hours: 24, page_size: 1, sort_by: 'value_pct', sort_order: 'desc' }),
  });

  const cheapest = stats.data?.offers[0];
  const best = deals.data?.offers[0];

  return (
    <li className="flex items-start gap-2 rounded-2xl border border-border bg-card p-3.5 pr-2">
      <div className="flex min-w-0 flex-1 flex-col gap-2">
      <Link href={href} className="flex min-w-0 flex-col gap-1">
        <span className="text-[15px] font-semibold">{profile.name}</span>
        <span className="text-[13px] text-foreground/80">{details}</span>
        <span className="tabular text-[13px] text-muted-foreground">
          {stats.data
            ? `${stats.data.total} ofert${cheapest ? ` · od ${formatPrice(cheapest.price_per_person)}/os.` : ''}`
            : 'Liczę oferty…'}
        </span>
        {deals.data && deals.data.total > 0 && best?.value && (
          <span className="tabular text-[13px] font-semibold text-value">
            {deals.data.total} {deals.data.total === 1 ? 'okazja' : 'okazji'} teraz · najlepsza −{Math.round(best.value.pct)}% ({best.hotel_name})
          </span>
        )}
      </Link>
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        Powiadamiaj:
        <select
          value={profile.notification_policy || 'HIGH_AND_MUST_SEE'}
          disabled={!profile.is_active || policy.isPending}
          onChange={(e) => policy.mutate(e.target.value)}
          className="h-8 rounded-lg border border-input bg-card px-2 text-xs text-foreground disabled:opacity-50"
        >
          <option value="MUST_SEE_ONLY">tylko super okazje</option>
          <option value="HIGH_AND_MUST_SEE">dobre ceny i lepsze</option>
          <option value="ALL_ALERTS">każdą pasującą ofertę</option>
        </select>
      </label>
      <label className="flex items-center gap-2 text-xs text-muted-foreground">
        Tylko gdy taniej niż zwykle o:
        <select
          value={profile.min_value_pct ? String(Number(profile.min_value_pct)) : ''}
          disabled={!profile.is_active || valueMin.isPending}
          onChange={(e) => valueMin.mutate(e.target.value ? Number(e.target.value) : null)}
          className="h-8 rounded-lg border border-input bg-card px-2 text-xs text-foreground disabled:opacity-50"
        >
          <option value="">bez progu</option>
          {[10, 15, 20, 30].map((v) => (
            <option key={v} value={v}>
              {v}%+
            </option>
          ))}
        </select>
      </label>
      <button
        type="button"
        onClick={() => setShowWhy((v) => !v)}
        aria-expanded={showWhy}
        className="flex w-fit items-center gap-1 text-xs font-semibold text-primary hover:underline"
      >
        <CircleHelp className="size-3.5" aria-hidden="true" />
        {showWhy ? 'Ukryj wyjaśnienie' : 'Dlaczego nie ma alertu?'}
      </button>
      {showWhy && <WhyNoAlertPanel profileId={profile.id} />}
      </div>
      <div className="flex flex-none flex-col items-end">
        <Button
          variant="ghost"
          size="icon"
          aria-label={profile.is_active ? 'Wyłącz powiadomienia' : 'Włącz powiadomienia'}
          aria-pressed={profile.is_active}
          onClick={() => toggle.mutate()}
          className={profile.is_active ? 'text-primary' : 'text-muted-foreground'}
        >
          {profile.is_active ? <Bell className="size-5" /> : <BellOff className="size-5" />}
        </Button>
        {confirm ? (
          <Button variant="destructive" size="sm" onClick={() => remove.mutate()}>
            Usuń
          </Button>
        ) : (
          <Button variant="ghost" size="icon" aria-label="Usuń wyszukiwanie" className="text-muted-foreground" onClick={() => setConfirm(true)}>
            <Trash2 className="size-5" />
          </Button>
        )}
      </div>
    </li>
  );
}

export function SavedSearches() {
  const profiles = useQuery({ queryKey: ['profiles'], queryFn: () => fetchTravelProfiles(false) });

  return (
    <section className="flex flex-col gap-2">
      <h2 className="text-[15px] font-semibold">Zapisane wyszukiwania</h2>
      {profiles.isPending ? (
        <div className="h-24 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />
      ) : profiles.isError ? (
        <p role="alert" className="rounded-2xl border border-border bg-card p-4 text-sm text-muted-foreground">
          Nie udało się pobrać zapisanych wyszukiwań.
        </p>
      ) : profiles.data.length === 0 ? (
        <p className="rounded-2xl border border-dashed border-input bg-card p-4 text-sm text-muted-foreground">
          Ustaw filtry w wyszukiwarce i kliknij „Zapisz wyszukiwanie”. Dostaniesz powiadomienie, gdy pojawi się okazja.
        </p>
      ) : (
        <ul className="flex flex-col gap-2">
          {profiles.data.map((p) => (
            <ProfileCard key={p.id} profile={p} />
          ))}
        </ul>
      )}
    </section>
  );
}
