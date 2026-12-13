'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';
import { Bell, BellOff, Trash2 } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { deleteTravelProfile, fetchOffers, fetchTravelProfiles, updateTravelProfile } from '@/lib/api';
import { formatPrice } from '@/lib/format';
import { profileToFilters } from '@/lib/profiles';
import { serializeFilters, summarize, toQueryParams } from '@/lib/searchParams';
import type { TravelProfile } from '@/types/api';

function ProfileCard({ profile }: { profile: TravelProfile }) {
  const qc = useQueryClient();
  const [confirm, setConfirm] = useState(false);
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
