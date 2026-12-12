'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { cn } from '@/lib/utils';
import { NAV_ITEMS } from './nav';

/** Dolny pasek na telefonie i tablecie; na komputerze zastępuje go boczne menu. */
export function BottomNav() {
  const pathname = usePathname();
  // Strona oferty ma własny pasek z ceną i przyciskiem do biura.
  if (pathname.startsWith('/oferta') || pathname.startsWith('/login')) return null;

  return (
    <nav
      aria-label="Główna nawigacja"
      className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-card pb-[env(safe-area-inset-bottom)] lg:hidden"
    >
      <ul className="mx-auto flex h-16 max-w-xl items-center justify-around">
        {NAV_ITEMS.filter((i) => i.mobile).map(({ href, label, icon: Icon, match }) => {
          const active = match(pathname);
          return (
            <li key={href}>
              <Link
                href={href}
                aria-current={active ? 'page' : undefined}
                className={cn(
                  'flex min-w-[68px] flex-col items-center gap-1 text-[11px] font-medium text-muted-foreground',
                  active && 'font-semibold text-primary',
                )}
              >
                <Icon className="size-[22px]" aria-hidden="true" />
                {label}
              </Link>
            </li>
          );
        })}
      </ul>
    </nav>
  );
}
