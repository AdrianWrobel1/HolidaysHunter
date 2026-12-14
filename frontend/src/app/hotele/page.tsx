import type { Metadata } from 'next';
import { Suspense } from 'react';

import { HotelsScreen } from '@/components/hotels/HotelsScreen';

export const metadata: Metadata = { title: 'Hotele' };

export default function HotelsPage() {
  return (
    <Suspense>
      <HotelsScreen />
    </Suspense>
  );
}
