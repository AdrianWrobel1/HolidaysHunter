import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { PlansScreen } from '@/components/together/PlansScreen';

export const metadata: Metadata = { title: 'Wybierzmy razem' };

export default function TogetherPage() {
  return (
    <PageShell title="Wybierzmy razem" description="Wspólne planowanie: link dla żony czy znajomych, każdy głosuje, a aplikacja pokazuje wspólnego faworyta.">
      <PlansScreen />
    </PageShell>
  );
}
