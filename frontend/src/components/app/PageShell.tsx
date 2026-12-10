import Link from 'next/link';

import { cn } from '@/lib/utils';

/** Wspólny kontener ekranu: wąska kolumna (mobile-first), miejsce na dolną nawigację. */
export function PageShell({
  title,
  children,
  className,
}: {
  title?: string;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <main className={cn('mx-auto w-full max-w-xl px-4 pb-24 pt-5', className)}>
      {title && <h1 className="mb-4 text-2xl font-bold tracking-tight">{title}</h1>}
      {children}
    </main>
  );
}

/** Tymczasowa informacja na ekranach, które jeszcze powstają. */
export function UnderConstruction({ what }: { what: string }) {
  return (
    <div className="rounded-2xl border border-dashed border-input bg-card p-5 text-sm text-muted-foreground">
      <p>{what} powstaje w ramach nowego wyglądu aplikacji.</p>
      <p className="mt-2">
        Do tego czasu stara wersja jest pod{' '}
        <Link href="/stare" className="font-semibold text-primary underline-offset-4 hover:underline">
          /stare
        </Link>
        .
      </p>
    </div>
  );
}
