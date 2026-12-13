'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { useCompare } from '@/lib/compare';
import { cn } from '@/lib/utils';
import { Logo } from './Logo';
import { ProfileSwitcher } from '@/components/profiles/ProfileSwitcher';
import { NAV_ITEMS } from './nav';
import { ThemeToggle } from './ThemeToggle';

/** Boczne menu na komputerze (od 1024 px szerokości). */
export function Sidebar() {
  const pathname = usePathname();
  const compare = useCompare();
  if (pathname.startsWith('/login')) return null;

  return (
    <aside className="fixed inset-y-0 left-0 z-40 hidden w-60 flex-col border-r border-border bg-card px-3 py-5 lg:flex">
      <Link href="/" className="mb-6 flex items-center gap-2 px-2">
        <Logo />
        <span className="text-[17px] font-bold tracking-tight">HolidaysHunter</span>
      </Link>
      <ProfileSwitcher className="mb-4" />
      <nav aria-label="Główna nawigacja" className="flex-1">
        <ul className="flex flex-col gap-1">
          {NAV_ITEMS.map(({ href, label, icon: Icon, match }) => {
            const active = match(pathname);
            const count = href === '/porownaj' ? compare.ids.length : 0;
            return (
              <li key={href}>
                <Link
                  href={href}
                  aria-current={active ? 'page' : undefined}
                  className={cn(
                    'flex h-10 items-center gap-3 rounded-lg px-3 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground',
                    active && 'bg-accent font-semibold text-accent-foreground hover:bg-accent hover:text-accent-foreground',
                  )}
                >
                  <Icon className="size-[18px]" aria-hidden="true" />
                  <span className="flex-1">{label}</span>
                  {count > 0 && (
                    <span className="rounded-full bg-primary px-1.5 text-[11px] font-bold text-primary-foreground">{count}</span>
                  )}
                </Link>
              </li>
            );
          })}
        </ul>
      </nav>
      <div className="flex flex-col gap-2 px-1">
        <span className="px-1 text-xs font-medium text-muted-foreground">Motyw</span>
        <ThemeToggle compact />
      </div>
    </aside>
  );
}
