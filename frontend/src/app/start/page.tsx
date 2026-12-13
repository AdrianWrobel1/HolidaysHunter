import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { StartWizard } from '@/components/onboarding/StartWizard';

export const metadata: Metadata = { title: 'Start' };

export default async function StartPage({ searchParams }: { searchParams: Promise<{ samouczek?: string }> }) {
  const { samouczek } = await searchParams;
  const tutorial = samouczek === '1';
  return (
    <PageShell
      title={tutorial ? 'Jak to działa' : 'Ustawmy Twoje okazje'}
      description={
        tutorial
          ? 'Najważniejsze rzeczy w HolidaysHunter w minutę.'
          : 'Krótki samouczek i kilka pytań. Na ich podstawie „Okazje” pokażą tylko to, co ma dla Ciebie sens. Wszystko zmienisz później w Profilu.'
      }
      width="narrow"
    >
      <StartWizard tutorialOnly={tutorial} />
    </PageShell>
  );
}
