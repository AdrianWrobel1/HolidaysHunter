'use client';

import Link from 'next/link';
import { useSyncExternalStore } from 'react';
import { ChevronLeft } from 'lucide-react';

import { LAST_SEARCH_KEY } from '@/components/search/lastSearch';

const subscribe = () => () => {};

/** "Wróć" do ostatniego wyszukiwania z filtrami (albo do startu, gdy oferta otwarta z linku). */
export function BackToSearch() {
  const href = useSyncExternalStore(
    subscribe,
    () => sessionStorage.getItem(LAST_SEARCH_KEY) ?? '/',
    () => '/',
  );
  return (
    <Link href={href} aria-label="Wróć do wyszukiwania" className="absolute left-3 top-3 flex size-11 items-center justify-center rounded-full bg-card shadow-sm">
      <ChevronLeft className="size-5" aria-hidden="true" />
    </Link>
  );
}
