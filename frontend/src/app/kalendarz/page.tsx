import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { CalendarScreen } from '@/components/calendar/CalendarScreen';

export const metadata: Metadata = { title: 'Kalendarz cen' };

export default function CalendarPage() {
  return (
    <PageShell title="Kalendarz najtańszych terminów" description="Kiedy i skąd lecieć najtaniej. Każda komórka to najtańsza oferta w danym dniu z danego lotniska.">
      <CalendarScreen />
    </PageShell>
  );
}
