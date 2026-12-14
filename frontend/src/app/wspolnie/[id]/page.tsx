import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { PlanScreen } from '@/components/together/PlanScreen';

export const metadata: Metadata = { title: 'Wybierzmy razem' };

export default async function PlanPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = await params;
  return (
    <PageShell>
      <PlanScreen id={id} />
    </PageShell>
  );
}
