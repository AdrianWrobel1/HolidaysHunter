import { Suspense } from 'react';
import Link from 'next/link';
import { Bell } from 'lucide-react';

import { PageShell } from '@/components/app/PageShell';
import { SearchScreen } from '@/components/search/SearchScreen';

export default function SearchPage() {
  return (
    <PageShell className="pt-3">
      <header className="mb-2 flex items-center justify-between">
        <div className="flex items-center gap-2">
          <span className="flex size-7 items-center justify-center rounded-lg bg-primary text-primary-foreground" aria-hidden="true">
            <svg width="18" height="18" viewBox="0 0 28 28" fill="none" stroke="currentColor" strokeWidth="2.4" strokeLinecap="round">
              <circle cx="14" cy="11" r="5" />
              <path d="M5 20c3-2 6-2 9 0s6 2 9 0" />
            </svg>
          </span>
          <h1 className="text-[17px] font-bold tracking-tight">HolidaysHunter</h1>
        </div>
        <Link href="/obserwowane" aria-label="Powiadomienia" className="flex size-11 items-center justify-center rounded-full hover:bg-secondary">
          <Bell className="size-[22px]" aria-hidden="true" />
        </Link>
      </header>
      <Suspense>
        <SearchScreen />
      </Suspense>
    </PageShell>
  );
}
