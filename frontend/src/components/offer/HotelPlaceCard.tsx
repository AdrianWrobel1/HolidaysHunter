'use client';

import { useQuery } from '@tanstack/react-query';

import { beachText, fetchHotelInfo, TAG_BY_CODE, transferText } from '@/lib/hotelInfo';
import type { OfferDetailResponse } from '@/types/api';
import { SectionCard } from './OfferSections';

/** Plaża, transfer z lotniska i udogodnienia hotelu (biura + OpenStreetMap). */
export function HotelPlaceCard({ offer }: { offer: OfferDetailResponse }) {
  const q = useQuery({ queryKey: ['hotel-info', offer.id], queryFn: () => fetchHotelInfo(offer.id), staleTime: 30 * 60_000, retry: 0 });
  const h = q.data;
  if (q.isPending) return null;
  if (q.isError || !h) return null;

  const beach = beachText(h.beach_m);
  const transfer = transferText(h.transfer_min);
  const map = h.latitude !== null && h.longitude !== null
    ? `https://www.openstreetmap.org/?mlat=${h.latitude}&mlon=${h.longitude}#map=15/${h.latitude}/${h.longitude}`
    : null;

  return (
    <SectionCard title="Plaża, transfer i hotel" aside={map ? <a href={map} target="_blank" rel="noreferrer" className="font-semibold text-primary hover:underline">mapa</a> : undefined}>
      <div className="grid gap-2 sm:grid-cols-2">
        <div className="rounded-xl bg-secondary/60 p-3">
          <p className="text-xs text-muted-foreground">🏖️ Plaża</p>
          <p className="text-sm font-semibold">
            {beach ?? (h.agency_says_beach ? 'przy plaży (wg biura)' : h.beach_checked ? 'brak plaży w promieniu 3 km na mapie' : 'jeszcze nie zmierzone')}
          </p>
          {beach && (
            <p className="text-xs text-muted-foreground">
              w linii prostej do najbliższej plaży na mapie OpenStreetMap{h.beach_name ? ` (${h.beach_name})` : ''}
              {h.coords_source === 'nominatim' ? '; położenie hotelu znalezione po nazwie, może być niedokładne' : ''}
            </p>
          )}
        </div>
        <div className="rounded-xl bg-secondary/60 p-3">
          <p className="text-xs text-muted-foreground">🚌 Transfer z lotniska</p>
          <p className="text-sm font-semibold">{transfer ?? (h.transfer_checked ? 'nieznany' : 'jeszcze nie policzony')}</p>
          {transfer && (
            <p className="text-xs text-muted-foreground">
              {h.airport_name ?? h.airport_iata}
              {h.airport_iata ? ` (${h.airport_iata})` : ''}
              {h.transfer_km ? `, ${h.transfer_km.toLocaleString('pl-PL')} km` : ''} ·{' '}
              {h.transfer_source === 'osrm' ? 'czas jazdy autem; autokar z postojami jedzie dłużej' : 'szacunek z odległości'}
            </p>
          )}
        </div>
      </div>
      {h.features.length > 0 ? (
        <ul className="flex flex-wrap gap-1.5">
          {h.features.map((f) => (
            <li key={f.code} className="rounded-full border border-border px-2.5 py-1 text-xs">
              <span aria-hidden="true">{TAG_BY_CODE[f.code]?.icon}</span> {TAG_BY_CODE[f.code]?.label ?? f.label}
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-xs text-muted-foreground">Biura nie podają udogodnień tego hotelu (aquapark, brodzik, animacje…).</p>
      )}
    </SectionCard>
  );
}
