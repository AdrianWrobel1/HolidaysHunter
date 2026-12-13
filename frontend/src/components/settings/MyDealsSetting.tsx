'use client';

import Link from 'next/link';

import { prefsSummary } from '@/components/deals/ForMe';
import { Button } from '@/components/ui/button';
import { useUserPreferences } from '@/lib/value';

/** Skrót ustawień z kreatora (co pokazuje zakładka Okazje). */
export function MyDealsSetting() {
  const { prefs, loaded } = useUserPreferences();
  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4">
      {!loaded ? (
        <p className="text-sm text-muted-foreground">Ładuję…</p>
      ) : prefs.onboarded ? (
        <>
          <p className="text-sm">{prefsSummary(prefs).join(' · ')}</p>
          <p className="text-xs text-muted-foreground">
            Okazja od −{prefs.min_value_pct}% taniej niż zwykle · ceny starsze niż {prefs.max_price_age_hours} godz. są blokowane
          </p>
        </>
      ) : (
        <p className="text-sm text-muted-foreground">Kreator jeszcze nie był uruchomiony, więc „Okazje” nie wiedzą, czego szukasz.</p>
      )}
      <div className="flex flex-wrap gap-2">
        <Button asChild variant="outline" size="sm">
          <Link href="/start">{prefs.onboarded ? 'Zmień w kreatorze' : 'Uruchom kreator'}</Link>
        </Button>
        <Button asChild variant="outline" size="sm">
          <Link href="/profil">Profil: pogoda, loty, czarna lista</Link>
        </Button>
      </div>
    </div>
  );
}
