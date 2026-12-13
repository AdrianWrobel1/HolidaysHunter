'use client';

import Link from 'next/link';
import { useEffect, useRef, useState } from 'react';
import { Check, ChevronDown, Settings2, Users } from 'lucide-react';

import { profileLabel, useSearchProfiles } from '@/lib/searchProfiles';
import { cn } from '@/lib/utils';

/**
 * Przełącznik "Szukam dla": który profil (osoba, skład, lotniska, budżet, czarna lista)
 * jest teraz aktywny. Przy jednym profilu pokazuje tylko link do dodania kolejnego.
 */
export function ProfileSwitcher({ className, hideWhenSingle = false }: { className?: string; hideWhenSingle?: boolean }) {
  const { profiles, current, loaded, activate } = useSearchProfiles();
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener('mousedown', close);
    return () => document.removeEventListener('mousedown', close);
  }, [open]);

  if (!loaded || !current) return null;
  if (profiles.length < 2 && hideWhenSingle) return null;

  return (
    <div ref={ref} className={cn('relative', className)}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        aria-haspopup="listbox"
        aria-expanded={open}
        className="flex h-10 w-full items-center gap-2 rounded-lg border border-border bg-background px-3 text-left text-sm hover:bg-secondary"
      >
        <Users className="size-4 flex-none text-muted-foreground" aria-hidden="true" />
        <span className="flex min-w-0 flex-1 flex-col leading-tight">
          <span className="text-[10px] uppercase tracking-wide text-muted-foreground">Szukam dla</span>
          <span className="truncate font-semibold">{profileLabel(current)}</span>
        </span>
        <ChevronDown className="size-4 flex-none text-muted-foreground" aria-hidden="true" />
      </button>
      {open && (
        <div
          role="listbox"
          aria-label="Profile wyszukiwania"
          className="absolute left-0 right-0 z-50 mt-1 min-w-[220px] overflow-hidden rounded-xl border border-border bg-card shadow-lg"
        >
          {profiles.map((p) => (
            <button
              key={p.id}
              type="button"
              role="option"
              aria-selected={p.is_current}
              disabled={activate.isPending}
              onClick={() => {
                setOpen(false);
                if (!p.is_current) activate.mutate(p.id);
              }}
              className="flex w-full items-center gap-2 px-3 py-2 text-left text-sm hover:bg-secondary"
            >
              <span className="flex min-w-0 flex-1 flex-col">
                <span className="truncate font-medium">{profileLabel(p)}</span>
                <span className="truncate text-xs text-muted-foreground">{p.party_label}</span>
              </span>
              {p.is_current && <Check className="size-4 flex-none text-primary" aria-hidden="true" />}
            </button>
          ))}
          <Link
            href="/profil#dla-kogo"
            onClick={() => setOpen(false)}
            className="flex items-center gap-2 border-t border-border px-3 py-2 text-sm text-muted-foreground hover:bg-secondary hover:text-foreground"
          >
            <Settings2 className="size-4" aria-hidden="true" />
            {profiles.length < 2 ? 'Dodaj profil dla kogoś' : 'Zarządzaj profilami'}
          </Link>
        </div>
      )}
    </div>
  );
}
