'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';

import { useCompare } from '@/lib/compare';
import { cn } from '@/lib/utils';
import { Logo } from './Logo';
import { ProfileSwitcher } from '@/components/profiles/ProfileSwitcher';
import { NAV_FOOTER, NAV_GROUPS, type NavItem } from './nav';
import { ThemeToggle } from './ThemeToggle';

function SidebarLink({ item, pathname, count = 0 }: { item: NavItem; pathname: string; count?: number }) {
  const { href, label, icon: Icon, match } = item;
  const active = match(pathname);
  return (
    <li>
      <Link
        href={href}
        aria-current={active ? 'page' : undefined}
        className={cn(
          'relative flex h-10 items-center gap-3 rounded-lg px-3 text-sm font-medium text-muted-foreground transition-colors hover:bg-secondary hover:text-foreground',
          active &&
            'bg-accent font-semibold text-accent-foreground before:absolute before:inset-y-2 before:-left-3 before:w-1 before:rounded-r-full before:bg-primary hover:bg-accent hover:text-accent-foreground',
        )}
      >
        <Icon className={cn('size-[18px] flex-none', active && 'text-primary')} aria-hidden="true" />
        <span className="flex-1 truncate">{label}</span>
        {count > 0 && (
          <span className="rounded-full bg-primary px-1.5 text-[11px] font-bold text-primary-foreground" aria-label={`${count} w porównaniu`}>
            {count}
          </span>
        )}
      </Link>
    </li>
  );
}

/** Boczne menu na komputerze (od 1024 px szerokości), pogrupowane według tego, co robisz. */
export function Sidebar() {
  const pathname = usePathname();
  const compare = useCompare();
  if (pathname.startsWith('/login')) return null;
  const countFor = (href: string) => (href === '/porownaj' ? compare.ids.length : 0);

  return (
    <aside className="fixed inset-y-0 left-0 z-40 hidden w-60 flex-col overflow-y-auto border-r border-border bg-card px-3 py-5 lg:flex">
      <Link href="/" className="mb-5 flex items-center gap-2 px-2">
        <Logo />
        <span className="text-[17px] font-bold tracking-tight">HolidaysHunter</span>
      </Link>
      <ProfileSwitcher className="mb-4" />
      <nav aria-label="Główna nawigacja" className="flex flex-1 flex-col gap-5">
        {NAV_GROUPS.map((group) => (
          <div key={group.id} className="flex flex-col gap-1">
            {group.title && (
              <h2 className="px-3 pb-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground/80">{group.title}</h2>
            )}
            <ul className="flex flex-col gap-0.5">
              {group.items.map((item) => (
                <SidebarLink key={item.href} item={item} pathname={pathname} count={countFor(item.href)} />
              ))}
            </ul>
          </div>
        ))}
        <div className="mt-auto flex flex-col gap-3 border-t border-border pt-3">
          <ul className="flex flex-col gap-0.5">
            {NAV_FOOTER.map((item) => (
              <SidebarLink key={item.href} item={item} pathname={pathname} />
            ))}
          </ul>
          <div className="px-1">
            <ThemeToggle compact />
          </div>
        </div>
      </nav>
    </aside>
  );
}
