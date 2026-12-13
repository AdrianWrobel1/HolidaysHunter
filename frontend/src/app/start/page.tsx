import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { StartWizard } from '@/components/onboarding/StartWizard';

export const metadata: Metadata = { title: 'Kreator' };

export default function StartPage() {
  return (
    <PageShell title="Ustawmy Twoje okazje" description="Pięć krótkich pytań. Na ich podstawie zakładka „Okazje” pokaże tylko to, co ma dla Ciebie sens." width="narrow">
      <StartWizard />
    </PageShell>
  );
}
