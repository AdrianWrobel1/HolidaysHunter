'use client';

import { AlertTriangle, ShieldAlert, Sun, Waves } from 'lucide-react';

import { cn } from '@/lib/utils';
import type { RiskItem } from '@/lib/trips';

const ICONS = { season: Waves, heat: Sun, safety: ShieldAlert } as const;

export function severityClass(s: number) {
  return s >= 3 ? 'text-destructive' : s === 2 ? 'text-notice' : 'text-muted-foreground';
}

export function RiskList({ items, compact = false }: { items: RiskItem[]; compact?: boolean }) {
  if (!items.length) return null;
  return (
    <ul className="flex flex-col gap-2">
      {items.map((r) => {
        const Icon = ICONS[r.kind] ?? AlertTriangle;
        return (
          <li key={r.code} className="flex gap-2.5">
            <Icon className={cn('mt-0.5 size-4 flex-none', severityClass(r.severity))} aria-hidden="true" />
            <div className="min-w-0">
              <div className="text-sm font-medium">
                {r.title} <span className={cn('text-xs font-normal', severityClass(r.severity))}>· ryzyko {r.severity_label}</span>
              </div>
              {!compact && <p className="text-xs leading-relaxed text-muted-foreground">{r.detail}</p>}
            </div>
          </li>
        );
      })}
    </ul>
  );
}
