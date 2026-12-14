import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { DiscoverScreen } from '@/components/discover/DiscoverScreen';

export const metadata: Metadata = { title: 'Odkrywaj' };

export default function DiscoverPage() {
  return (
    <PageShell
      title="Odkrywaj"
      description={
        <span className="hidden sm:inline">
          Nie wiesz, dokąd jechać? Przesuwaj karty: w prawo tak, w lewo nie, w górę bardzo. Najpierw widzisz oferty tańsze niż zwykle, a aplikacja z każdą kartą lepiej zna Twój gust.
        </span>
      }
    >
      <DiscoverScreen />
    </PageShell>
  );
}
