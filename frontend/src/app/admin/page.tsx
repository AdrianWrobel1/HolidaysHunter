import type { Metadata } from 'next';

import { AdminPanel, AdminRefreshButton } from '@/components/admin/AdminPanel';
import { PageShell } from '@/components/app/PageShell';

export const metadata: Metadata = { title: 'Panel' };

export default function AdminPage() {
  return (
    <PageShell
      title="Panel"
      description="Co działa w tle: importy z biur, zadania, błędy, baza i powiadomienia."
      actions={<AdminRefreshButton />}
    >
      <AdminPanel />
    </PageShell>
  );
}
