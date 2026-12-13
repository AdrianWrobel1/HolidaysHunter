import type { Metadata } from 'next';
import { Suspense } from 'react';

import { PageShell } from '@/components/app/PageShell';
import { FlightsScreen } from '@/components/flights/FlightsScreen';

export const metadata: Metadata = { title: 'Loty' };

export default function FlightsPage() {
  return (
    <PageShell title="Loty" description="Tanie loty z polskich lotnisk: okazje vs zwykła cena na trasie, kierunki „dokądkolwiek”, kalendarz cen i alerty na Telegram.">
      <Suspense>
        <FlightsScreen />
      </Suspense>
    </PageShell>
  );
}
