'use client';

import { useTheme } from 'next-themes';
import { useSyncExternalStore } from 'react';
import { Monitor, Moon, Sun } from 'lucide-react';

import { cn } from '@/lib/utils';

const OPTIONS = [
  { value: 'light', label: 'Jasny', icon: Sun },
  { value: 'dark', label: 'Ciemny', icon: Moon },
  { value: 'system', label: 'Systemowy', icon: Monitor },
] as const;

const subscribe = () => () => {};

/** Wybór motywu: jasny, ciemny albo zgodny z telefonem. */
export function ThemeToggle({ compact = false }: { compact?: boolean }) {
  const { theme, setTheme } = useTheme();
  // Motyw jest znany dopiero w przeglądarce; na serwerze nic nie zaznaczamy.
  const mounted = useSyncExternalStore(subscribe, () => true, () => false);

  return (
    <div role="radiogroup" aria-label="Motyw" className="grid grid-cols-3 gap-1 rounded-xl bg-secondary p-1">
      {OPTIONS.map(({ value, label, icon: Icon }) => {
        const active = mounted && theme === value;
        return (
          <button
            key={value}
            type="button"
            role="radio"
            aria-checked={active}
            onClick={() => setTheme(value)}
            title={label}
            className={cn(
              'flex items-center justify-center gap-1.5 rounded-lg text-sm font-medium text-muted-foreground transition-colors',
              compact ? 'h-8' : 'h-10',
              active && 'bg-card text-foreground shadow-sm',
            )}
          >
            <Icon className="size-4" aria-hidden="true" />
            {compact ? <span className="sr-only">{label}</span> : label}
          </button>
        );
      })}
    </div>
  );
}
