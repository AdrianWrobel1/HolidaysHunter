import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { TodayScreen } from '@/components/today/TodayScreen';

export const metadata: Metadata = { title: 'Dziś' };

export default function TodayPage() {
  return (
    <PageShell title="Dziś">
      <TodayScreen />
    </PageShell>
  );
}
