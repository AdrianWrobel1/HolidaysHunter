import type { Metadata } from 'next';

import { PageShell } from '@/components/app/PageShell';
import { HotelScreen } from '@/components/hotel/HotelScreen';

export const metadata: Metadata = { title: 'Hotel' };

export default async function HotelPage({ searchParams }: { searchParams: Promise<{ nazwa?: string; kraj?: string }> }) {
  const { nazwa = '', kraj = '' } = await searchParams;
  return (
    <PageShell>
      <HotelScreen name={nazwa} country={kraj} />
    </PageShell>
  );
}
