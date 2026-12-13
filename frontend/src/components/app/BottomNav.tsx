'use client';

import Link from 'next/link';
import { usePathname } from 'next/navigation';
import { useEffect, useState } from 'react';

import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet';
import { useCompare } from '@/lib/compare';
import { cn } from '@/lib/utils';
import { isMoreActive, MOBILE_TABS, MORE_GROUPS, MORE_TAB } from './nav';
import { ThemeToggle } from './ThemeToggle';

const tabClass = (active: boolean) =>
  cn(
    'relative flex h-full w-full flex-col items-center justify-center gap-1 text-[11px] font-medium text-muted-foreground transition-colors',
    active && 'font-semibold text-primary',
  );

/** Wskaźnik aktywnej zakładki: „pigułka” pod ikoną, jak w Material 3. */
function TabIcon({ icon: Icon, active }: { icon: React.ComponentType<{ className?: string }>; active: boolean }) {
  return (
    <span className={cn('flex h-7 w-14 items-center justify-center rounded-full transition-colors', active && 'bg-accent')}>
      <Icon className="size-[22px]" aria-hidden="true" />
    </span>
  );
}

/** Dolny pasek na telefonie i tablecie: 4 najważniejsze zakładki + „Więcej”. Na komputerze zastępuje go boczne menu. */
export function BottomNav() {
  const pathname = usePathname();
  const compare = useCompare();
  const [moreOpen, setMoreOpen] = useState(false);
  // Po przejściu na układ komputerowy (np. obrót tabletu) panel jest ukryty, ale jego tło zostałoby – zamknij go.
  useEffect(() => {
    if (!moreOpen) return;
    const mq = window.matchMedia('(min-width: 1024px)');
    const close = () => mq.matches && setMoreOpen(false);
    close();
    mq.addEventListener('change', close);
    return () => mq.removeEventListener('change', close);
  }, [moreOpen]);
  // Strona oferty ma własny pasek z ceną i przyciskiem do biura.
  if (pathname.startsWith('/oferta') || pathname.startsWith('/login')) return null;
  const moreActive = isMoreActive(pathname);

  return (
    <Sheet open={moreOpen} onOpenChange={setMoreOpen}>
      <nav
        aria-label="Główna nawigacja"
        className="fixed inset-x-0 bottom-0 z-40 border-t border-border bg-card/95 pb-[env(safe-area-inset-bottom)] backdrop-blur lg:hidden"
      >
        <ul className="mx-auto grid h-16 max-w-xl grid-cols-5">
          {MOBILE_TABS.map(({ href, label, short, icon, match }) => {
            const active = match(pathname);
            return (
              <li key={href}>
                <Link href={href} aria-current={active ? 'page' : undefined} className={tabClass(active)}>
                  <TabIcon icon={icon} active={active} />
                  {short ?? label}
                </Link>
              </li>
            );
          })}
          <li>
            <button
              type="button"
              onClick={() => setMoreOpen(true)}
              aria-haspopup="dialog"
              aria-expanded={moreOpen}
              aria-current={moreActive ? 'page' : undefined}
              className={tabClass(moreActive)}
            >
              <TabIcon icon={MORE_TAB.icon} active={moreActive} />
              {MORE_TAB.label}
              {compare.ids.length > 0 && (
                <span className="absolute right-[calc(50%-22px)] top-2 size-2 rounded-full bg-primary" aria-hidden="true" />
              )}
            </button>
          </li>
        </ul>
      </nav>
      <SheetContent aria-describedby="more-desc" className="lg:hidden">
        <div className="flex flex-col gap-1 px-5 pb-2 pt-5">
          <SheetTitle>Więcej</SheetTitle>
          <SheetDescription id="more-desc">Pozostałe narzędzia, profil i ustawienia.</SheetDescription>
        </div>
        <div className="flex flex-col gap-4 overflow-y-auto px-4 pb-[calc(env(safe-area-inset-bottom)+1rem)] pt-2">
          {MORE_GROUPS.map((group) => (
            <section key={group.id} className="flex flex-col gap-1.5">
              <h3 className="px-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">{group.title}</h3>
              <ul className="flex flex-col overflow-hidden rounded-2xl border border-border bg-card">
                {group.items.map(({ href, label, hint, icon: Icon, match }) => {
                  const active = match(pathname);
                  const count = href === '/porownaj' ? compare.ids.length : 0;
                  return (
                    <li key={href} className="border-b border-border last:border-b-0">
                      <Link
                        href={href}
                        onClick={() => setMoreOpen(false)}
                        aria-current={active ? 'page' : undefined}
                        className={cn('flex min-h-14 items-center gap-3 px-3 py-2.5 hover:bg-secondary', active && 'bg-accent')}
                      >
                        <span className="flex size-9 flex-none items-center justify-center rounded-xl bg-secondary text-primary">
                          <Icon className="size-[18px]" aria-hidden="true" />
                        </span>
                        <span className="flex min-w-0 flex-1 flex-col">
                          <span className="text-sm font-semibold">{label}</span>
                          <span className="truncate text-xs text-muted-foreground">{hint}</span>
                        </span>
                        {count > 0 && (
                          <span className="rounded-full bg-primary px-1.5 text-[11px] font-bold text-primary-foreground">{count}</span>
                        )}
                      </Link>
                    </li>
                  );
                })}
              </ul>
            </section>
          ))}
          <section className="flex flex-col gap-1.5">
            <h3 className="px-1 text-[11px] font-semibold uppercase tracking-wider text-muted-foreground">Motyw</h3>
            <ThemeToggle compact />
          </section>
        </div>
      </SheetContent>
    </Sheet>
  );
}
