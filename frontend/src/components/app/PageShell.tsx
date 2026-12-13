import { ProfileSwitcher } from '@/components/profiles/ProfileSwitcher';
import { cn } from '@/lib/utils';

/**
 * Wspólny kontener ekranu. Na telefonie wąska kolumna z miejscem na dolny pasek,
 * na komputerze szeroka treść obok bocznego menu.
 */
export function PageShell({
  title,
  description,
  actions,
  children,
  className,
  width = 'wide',
}: {
  title?: string;
  description?: React.ReactNode;
  actions?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
  /** narrow = formularze (ustawienia), wide = listy i siatki ofert */
  width?: 'narrow' | 'wide';
}) {
  return (
    <main
      className={cn(
        'mx-auto w-full max-w-xl px-4 pb-24 pt-5 lg:px-8 lg:pb-12 lg:pt-8',
        width === 'wide' ? 'lg:max-w-[1400px]' : 'lg:max-w-5xl',
        className,
      )}
    >
      {/* telefon: przełącznik profilu nad tytułem, gdy jest więcej niż jeden profil */}
      <ProfileSwitcher hideWhenSingle className="mb-3 lg:hidden" />
      {(title || actions) && (
        <div className="mb-4 flex flex-wrap items-end justify-between gap-3 lg:mb-6">
          <div className="flex flex-col gap-1">
            {title && <h1 className="text-2xl font-bold tracking-tight lg:text-3xl">{title}</h1>}
            {description && <p className="text-sm text-muted-foreground">{description}</p>}
          </div>
          {actions}
        </div>
      )}
      {children}
    </main>
  );
}
