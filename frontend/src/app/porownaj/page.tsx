import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { CompareScreen } from '@/components/compare/CompareScreen';

export const metadata: Metadata = { title: 'Porównanie' };

export default function ComparePage() {
  return (
    <PageShell title="Porównanie" description="Do 4 ofert obok siebie: cena, prawdziwy koszt, pogoda i opinie.">
      <CompareScreen />
    </PageShell>
  );
}
