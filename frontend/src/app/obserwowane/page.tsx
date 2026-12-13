import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { PurchasesList } from '@/components/trips/PurchasesList';
import { AlertsList } from '@/components/watch/AlertsList';
import { PastedLinks } from '@/components/watch/PastedLinks';
import { SavedSearches } from '@/components/watch/SavedSearches';
import { WatchedHotels } from '@/components/watch/WatchedHotels';
import { WatchedOffers } from '@/components/watch/WatchedOffers';

export const metadata: Metadata = { title: 'Obserwowane' };

export default function WatchlistPage() {
  return (
    <PageShell title="Obserwowane">
      <div className="flex flex-col gap-6 lg:grid lg:grid-cols-2 lg:items-start lg:gap-8">
        <div className="flex flex-col gap-6 lg:order-2">
          <AlertsList />
        </div>
        <div className="flex flex-col gap-6 lg:order-1">
          <PurchasesList />
          <PastedLinks />
          <WatchedOffers />
          <WatchedHotels />
          <SavedSearches />
        </div>
      </div>
    </PageShell>
  );
}
