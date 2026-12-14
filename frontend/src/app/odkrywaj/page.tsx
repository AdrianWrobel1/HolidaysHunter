import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { DiscoverScreen } from '@/components/discover/DiscoverScreen';

export const metadata: Metadata = { title: 'Odkrywaj' };

export default function DiscoverPage() {
  // Na telefonie bez nagłówka: karta i przyciski muszą zmieścić się nad dolnym paskiem.
  return (
    <PageShell className="pt-3 lg:pt-8">
      <div className="mb-4 hidden flex-col gap-1 lg:mb-6 lg:flex">
        <h1 className="text-3xl font-bold tracking-tight">Odkrywaj</h1>
        <p className="text-sm text-muted-foreground">
          Nie wiesz, dokąd jechać? Przesuwaj karty: w prawo tak, w lewo nie, w górę bardzo. Najpierw widzisz oferty tańsze niż zwykle, a aplikacja z
          każdą kartą lepiej zna Twój gust.
        </p>
      </div>
      <h2 className="sr-only lg:hidden">Odkrywaj</h2>
      <DiscoverScreen />
    </PageShell>
  );
}
