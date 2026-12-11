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

