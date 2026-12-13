import type { Metadata } from 'next';
import Link from 'next/link';
import { Suspense } from 'react';
import { Compass } from 'lucide-react';

import { PageShell } from '@/components/app/PageShell';
import { DealsScreen } from '@/components/deals/DealsScreen';

export const metadata: Metadata = { title: 'Okazje' };

export default function DealsPage() {
  return (
    <PageShell title="Okazje" description="Oferty wyraźnie tańsze niż zwykle, dopasowane do Twoich ustawień. Pełna lista jest w „Szukaj”.">
      <Link
        href="/gdziekolwiek"
        className="mb-4 flex items-center gap-3 rounded-2xl border border-border bg-accent px-4 py-3 text-sm hover:bg-secondary"
      >
        <Compass className="size-5 flex-none text-primary" aria-hidden="true" />
        <span>
          <b>Jadę gdziekolwiek</b>
          <span className="block text-xs text-muted-foreground">Budżet i termin → 3 najlepsze wyjazdy, pakiet albo lot + hotel</span>
        </span>
      </Link>
      <Suspense>
        <DealsScreen />
      </Suspense>
    </PageShell>
  );
}
