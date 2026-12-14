import type { Metadata } from 'next';
import { Suspense } from 'react';

import { MapScreen } from '@/components/map/MapScreen';

export const metadata: Metadata = { title: 'Mapa okazji' };

export default function MapPage() {
  return (
    <Suspense>
      <MapScreen />
    </Suspense>
  );
}
