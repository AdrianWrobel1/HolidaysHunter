import { Suspense } from 'react';
import Link from 'next/link';
import { Bell } from 'lucide-react';

import { Logo } from '@/components/app/Logo';
import { PageShell } from '@/components/app/PageShell';
import { StartCard } from '@/components/onboarding/Tutorial';
import { SearchScreen } from '@/components/search/SearchScreen';

export default function SearchPage() {
  return (
    <PageShell className="pt-3 lg:pt-6">
      <header className="mb-2 flex items-center justify-between lg:hidden">
        <div className="flex items-center gap-2">
          <Logo />
          <h1 className="text-[17px] font-bold tracking-tight">HolidaysHunter</h1>
        </div>
        <Link href="/obserwowane" aria-label="Powiadomienia" className="flex size-11 items-center justify-center rounded-full hover:bg-secondary">
          <Bell className="size-[22px]" aria-hidden="true" />
        </Link>
      </header>
      <h1 className="mb-4 hidden text-3xl font-bold tracking-tight lg:block">Szukaj wakacji</h1>
      <StartCard />
      <Suspense>
        <SearchScreen />
      </Suspense>
    </PageShell>
  );
}
