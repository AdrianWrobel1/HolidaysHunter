import type { Metadata } from 'next';
import { Suspense } from 'react';

import { PageShell } from '@/components/app/PageShell';
import { DealsScreen } from '@/components/deals/DealsScreen';

export const metadata: Metadata = { title: 'Okazje' };

export default function DealsPage() {
  return (
    <PageShell title="Okazje" description="Najlepsze ceny względem podobnych ofert i wyjazdy last minute.">
      <Suspense>
        <DealsScreen />
      </Suspense>
    </PageShell>
  );
}
