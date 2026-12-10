'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { Heart, Search, SlidersHorizontal } from 'lucide-react';

import { cn } from '@/lib/utils';

const ITEMS = [
  { href: '/', label: 'Szukaj', icon: Search, match: (p: string) => p === '/' || p.startsWith('/oferta') },
  { href: '/obserwowane', label: 'Obserwowane', icon: Heart, match: (p: string) => p.startsWith('/obserwowane') },
  { href: '/ustawienia', label: 'Ustawienia', icon: SlidersHorizontal, match: (p: string) => p.startsWith('/ustawienia') },
];

export function BottomNav() {
  const pathname = usePathname();
  // Strona oferty ma własny pasek z ceną i przyciskiem do biura.
  if (pathname.startsWith('/stare') || pathname.startsWith('/oferta')) return null;

  return (
    <nav
      aria-label="Główna nawigacja"
      className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-card pb-[env(safe-area-inset-bottom)]"
    >
      <ul className="mx-auto flex h-16 max-w-xl items-center justify-around">
        {ITEMS.map(({ href, label, icon: Icon, match }) => {
          const active = match(pathname);
          return (
            <li key={href}>
              <Link
                href={href}
                aria-current={active ? 'page' : undefined}
                className={cn(
                  'flex min-w-[72px] flex-col items-center gap-1 text-[11px] font-medium text-muted-foreground',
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
