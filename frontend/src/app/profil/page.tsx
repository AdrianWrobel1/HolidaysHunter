import type { Metadata } from 'next';
import Link from 'next/link';
import { SlidersHorizontal } from 'lucide-react';

import { PageShell } from '@/components/app/PageShell';
import { ProfileScreen } from '@/components/profile/ProfileScreen';
import { PROFILE_SECTIONS } from '@/components/profile/sections';

export const metadata: Metadata = { title: 'Profil' };

export default function ProfilePage() {
  return (
    <PageShell
      title="Profil"
      description="Jak podróżujesz, jaką pogodę lubisz i czego nie chcesz widzieć."
      width="narrow"
      actions={
        <Link href="/ustawienia" className="inline-flex h-9 items-center gap-2 rounded-lg border border-input px-3 text-sm font-medium hover:bg-secondary">
          <SlidersHorizontal className="size-4" aria-hidden="true" />
          Ustawienia aplikacji
        </Link>
      }
    >
      <div className="lg:grid lg:grid-cols-[180px_minmax(0,1fr)] lg:gap-10">
        <nav aria-label="Sekcje profilu" className="sticky top-8 hidden self-start lg:block">
          <ul className="flex flex-col gap-0.5 text-sm">
            {PROFILE_SECTIONS.map((s) => (
              <li key={s.id}>
                <a href={`#${s.id}`} className="block rounded-lg px-3 py-2 text-muted-foreground hover:bg-secondary hover:text-foreground">
                  {s.label}
                </a>
              </li>
            ))}
          </ul>
        </nav>
        <ProfileScreen />
      </div>
    </PageShell>
  );
}
