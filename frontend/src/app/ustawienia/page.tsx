import type { Metadata } from 'next';

import { PageShell, UnderConstruction } from '@/components/app/PageShell';

export const metadata: Metadata = { title: 'Ustawienia' };

export default function SettingsPage() {
  return (
    <PageShell title="Ustawienia">
      <UnderConstruction what="Ekran ustawień" />
    </PageShell>
  );
}
