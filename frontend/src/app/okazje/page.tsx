import type { Metadata } from 'next';
import { Suspense } from 'react';

import { PageShell } from '@/components/app/PageShell';
import { DealsScreen } from '@/components/deals/DealsScreen';

export const metadata: Metadata = { title: 'Okazje' };

export default function DealsPage() {
  return (
    <PageShell title="Okazje" description="Oferty wyraźnie tańsze niż zwykle, dopasowane do Twoich ustawień. Pełna lista jest w „Szukaj”.">
      <Suspense>
        <DealsScreen />
      </Suspense>
    </PageShell>
  );
}
