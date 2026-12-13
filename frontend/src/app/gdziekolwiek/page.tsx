import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { AnywhereScreen } from '@/components/trips/AnywhereScreen';

export const metadata: Metadata = { title: 'Jadę gdziekolwiek' };

export default function AnywherePage() {
  return (
    <PageShell
      title="Jadę gdziekolwiek"
      description="Podaj budżet i termin, a dostaniesz 3 najlepsze wyjazdy: pakiet albo lot + hotel, każdy z uzasadnieniem z prawdziwych cen."
    >
      <AnywhereScreen />
    </PageShell>
  );
}
