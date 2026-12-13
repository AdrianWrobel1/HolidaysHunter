import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { VacationScreen } from '@/components/vacation/VacationScreen';

export const metadata: Metadata = { title: 'Urlop' };

export default function VacationPage() {
  return (
    <PageShell
      title="Najwięcej wolnego za najmniej urlopu"
      description="Podaj, ile dni urlopu masz na wyjazd i kiedy pracujesz. Policzymy święta, weekendy i ferie i pokażemy terminy oraz oferty, które dają najwięcej odpoczynku."
    >
      <VacationScreen />
    </PageShell>
  );
}
