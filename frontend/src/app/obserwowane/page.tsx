import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { AlertsList } from '@/components/watch/AlertsList';
import { SavedSearches } from '@/components/watch/SavedSearches';

export const metadata: Metadata = { title: 'Obserwowane' };

export default function WatchlistPage() {
  return (
    <PageShell title="Obserwowane">
      <div className="flex flex-col gap-6">
        <AlertsList />
        <SavedSearches />
      </div>
    </PageShell>
  );
}
