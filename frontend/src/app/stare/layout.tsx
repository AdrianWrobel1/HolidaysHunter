import type { Metadata } from 'next';

export const metadata: Metadata = { title: 'Stara wersja' };

/** Stary interfejs z zakładkami, zostaje tylko do czasu, aż nowe ekrany go zastąpią. */
export default function LegacyLayout({ children }: { children: React.ReactNode }) {
  return (
    <div className="dark flex min-h-screen flex-col bg-[#0b0f19] text-slate-100 selection:bg-indigo-500 selection:text-white">
      {children}
    </div>
  );
}
