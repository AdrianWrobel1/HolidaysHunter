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

  const cheapest = stats.data?.offers[0];

  return (
    <li className="flex items-start gap-2 rounded-2xl border border-border bg-card p-3.5 pr-2">
      <Link href={href} className="flex min-w-0 flex-1 flex-col gap-1">
        <span className="text-[15px] font-semibold">{profile.name}</span>
        <span className="text-[13px] text-foreground/80">{details}</span>
        <span className="tabular text-[13px] text-muted-foreground">
          {stats.data
            ? `${stats.data.total} ofert${cheapest ? ` · od ${formatPrice(cheapest.price_per_person)}/os.` : ''}`
            : 'Liczę oferty…'}
        </span>
      </Link>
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
