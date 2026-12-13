import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { MyTripsScreen } from '@/components/trips/MyTripsScreen';

export const metadata: Metadata = { title: 'Moje wyjazdy' };

export default function MyTripsPage() {
  return (
    <PageShell title="Moje wyjazdy" description="Odliczanie do wylotu i lista rzeczy do załatwienia: dokumenty, EKUZ, ubezpieczenie, dopłata, odprawa, dojazd.">
      <MyTripsScreen />
    </PageShell>
  );
}
