import * as React from 'react';

import { cn } from '@/lib/utils';

/** Pigułka-przełącznik do filtrów (aria-pressed). */
function Chip({ selected, className, ...props }: React.ComponentProps<'button'> & { selected?: boolean }) {
  return (
    <button
      type="button"
      aria-pressed={selected}
      className={cn(
        'inline-flex h-9 shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-3 text-[13px] font-medium transition-colors',
        selected
          ? 'border-foreground bg-foreground font-semibold text-background'
          : 'border-input bg-card text-foreground hover:bg-secondary',
        className,
      )}
      {...props}
    />
  );
}

export { Chip };
