'use client';

import { usePathname } from 'next/navigation';

import { BottomNav } from '@/components/app/BottomNav';
import { Sidebar } from '@/components/app/Sidebar';
import { FirstRunGate } from '@/components/onboarding/Tutorial';

/** Strony dla gości (link do głosowania) bez logowania: bez menu i bez zapytań o dane właściciela. */
export const isGuestPath = (pathname: string) => pathname.startsWith('/glosuj/');

export function AppFrame({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (isGuestPath(pathname)) return <>{children}</>;
  return (
    <>
      <FirstRunGate />
      <Sidebar />
      <div className="lg:pl-60">{children}</div>
      <BottomNav />
    </>
  );
}
