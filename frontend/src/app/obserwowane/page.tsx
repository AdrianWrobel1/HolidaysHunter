import type { Metadata } from 'next';

import { PageShell, UnderConstruction } from '@/components/app/PageShell';

export const metadata: Metadata = { title: 'Obserwowane' };

export default function WatchlistPage() {
  return (
    <PageShell title="Obserwowane">
      <UnderConstruction what="Ekran obserwowanych ofert i alertów" />
    </PageShell>
  );
}
