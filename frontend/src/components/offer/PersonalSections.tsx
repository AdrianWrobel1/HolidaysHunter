'use client';

import Link from 'next/link';
import { Building2, EyeOff, Hotel } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { formatPrice } from '@/lib/format';
import { hotelHref, restTime, useBlacklist, useWatchedHotels } from '@/lib/personal';
import { cn } from '@/lib/utils';
import { useUserPreferences } from '@/lib/value';
import type { OfferResponse } from '@/types/api';
import { SectionCard } from './OfferSections';

/** Ile naprawdę odpoczywasz i ile kosztuje godzina wypoczynku. */
export function RestTimeCard({ offer }: { offer: OfferResponse }) {
  const { prefs } = useUserPreferences();
  const r = restTime(offer, prefs.flights);
  const share = r.nominalHours ? Math.round((r.hours / r.nominalHours) * 100) : 0;
  return (
    <SectionCard title="Realny czas wypoczynku" aside={r.estimated ? 'szacunek, brak godzin lotów' : 'szacunek'}>
      <div className="grid grid-cols-3 gap-2">
        <div className="rounded-xl bg-secondary px-3 py-2.5">
          <div className="text-xs text-muted-foreground">W hotelu</div>
          <div className="tabular text-[15px] font-semibold">{r.days.toLocaleString('pl-PL')} doby</div>
          <div className="text-[11px] text-muted-foreground">{r.hours} h · {share}% z {offer.duration_nights} nocy</div>
        </div>
        <div className="rounded-xl bg-secondary px-3 py-2.5">
          <div className="text-xs text-muted-foreground">Godzina wypoczynku</div>
          <div className="tabular text-[15px] font-semibold">{formatPrice(r.costPerHour)}</div>
          <div className="text-[11px] text-muted-foreground">na osobę</div>
        </div>
        <div className="rounded-xl bg-secondary px-3 py-2.5">
          <div className="text-xs text-muted-foreground">Hotel</div>
          <div className="tabular text-[15px] font-semibold">
            {r.arriveHotel} → {r.leaveHotel}
          </div>
          <div className="text-[11px] text-muted-foreground">przyjazd → wyjazd</div>
        </div>
      </div>
      {r.lost.length > 0 && (
        <ul className="flex flex-col gap-1 text-xs text-notice">
          {r.lost.map((l) => (
            <li key={l}>{l}</li>
          ))}
        </ul>
      )}
      <p className="text-xs text-muted-foreground">
        {r.estimated ? 'Biuro nie podało godzin lotów, przyjęliśmy wylot i powrót w południe. ' : `Wylot ${offer.outbound_time}, powrót ${offer.return_time}. `}
        Lot ok. {r.flightHours.toLocaleString('pl-PL')} h, transfer {prefs.flights.transfer_hours.toLocaleString('pl-PL')} h (zmienisz w Profilu), bez różnicy stref czasowych.
      </p>
    </SectionCard>
  );
}

/** Wszystkie warianty hotelu, obserwuj hotel, ukryj hotel lub kraj. */
export function HotelActions({ offer, className }: { offer: OfferResponse; className?: string }) {
  const { add, blacklist } = useBlacklist();
  const { hotels, watch, unwatch } = useWatchedHotels();
  const key = offer.hotel_name.trim().toLowerCase();
  const watched = hotels.some((h) => h.name.trim().toLowerCase() === key && h.country === offer.country);
  const hidden = blacklist.hotels.some((h) => h.name.trim().toLowerCase() === key && h.country === offer.country);
  return (
    <div className={cn('flex flex-wrap gap-2', className)}>
      <Button asChild variant="outline" size="sm">
        <Link href={hotelHref(offer)}>
          <Hotel aria-hidden="true" />
          Wszystkie terminy hotelu
        </Link>
      </Button>
      <Button
        variant={watched ? 'secondary' : 'outline'}
        size="sm"
        aria-pressed={watched}
        disabled={watch.isPending || unwatch.isPending}
        onClick={() => (watched ? unwatch.mutate({ name: offer.hotel_name, country: offer.country }) : watch.mutate({ name: offer.hotel_name, country: offer.country }))}
        title="Pokażemy najtańszy termin i damy znać w Obserwowanych, gdy hotel wróci do sprzedaży"
      >
        <Building2 aria-hidden="true" />
        {watched ? 'Obserwujesz hotel' : 'Obserwuj hotel'}
      </Button>
      <Button
        variant="ghost"
        size="sm"
        disabled={hidden || add.isPending}
        onClick={() => add.mutate({ kind: 'hotel', value: offer.hotel_name, country: offer.country })}
      >
        <EyeOff aria-hidden="true" />
        {hidden ? 'Hotel ukryty' : 'Ukryj hotel'}
      </Button>
      {!blacklist.countries.includes(offer.country) && (
        <Button variant="ghost" size="sm" disabled={add.isPending} onClick={() => add.mutate({ kind: 'country', value: offer.country })}>
          <EyeOff aria-hidden="true" />
          Ukryj kraj: {offer.country}
        </Button>
      )}
    </div>
  );
}
