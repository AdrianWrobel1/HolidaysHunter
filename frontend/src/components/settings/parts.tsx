'use client';

import { cn } from '@/lib/utils';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';

export function SettingsSection({
  id,
  title,
  description,
  children,
  className,
}: {
  id?: string;
  title: string;
  description?: React.ReactNode;
  children: React.ReactNode;
  className?: string;
}) {
  return (
    <section id={id} className={cn('flex scroll-mt-6 flex-col gap-2', className)}>
      <h2 className="text-[13px] font-semibold uppercase tracking-wide text-muted-foreground">{title}</h2>
      {description && <p className="-mt-1 text-xs text-muted-foreground">{description}</p>}
      {children}
    </section>
  );
}

/** Biała karta z wierszami ustawień oddzielonymi linią. */
export function SettingsCard({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn('divide-y divide-border overflow-hidden rounded-2xl border border-border bg-card', className)}>{children}</div>;
}

export function Row({ label, hint, children, htmlFor }: { label: string; hint?: React.ReactNode; children: React.ReactNode; htmlFor?: string }) {
  return (
    <div className="flex min-h-[56px] items-center justify-between gap-3 px-3.5 py-2.5">
      <label htmlFor={htmlFor} className="flex min-w-0 flex-col gap-0.5">
        <span className="text-sm">{label}</span>
        {hint && <span className="text-xs text-muted-foreground">{hint}</span>}
      </label>
      <div className="flex flex-none items-center gap-2">{children}</div>
    </div>
  );
}

export function SwitchRow({
  id,
  label,
  hint,
  checked,
  onChange,
  disabled,
}: {
  id: string;
  label: string;
  hint?: React.ReactNode;
  checked: boolean;
  onChange: (v: boolean) => void;
  disabled?: boolean;
}) {
  return (
    <Row label={label} hint={hint} htmlFor={id}>
      <Switch id={id} checked={checked} onCheckedChange={onChange} disabled={disabled} />
    </Row>
  );
}

export function NumberRow({
  id,
  label,
  hint,
  value,
  onChange,
  suffix,
  min = 0,
  max,
  step = 1,
}: {
  id: string;
  label: string;
  hint?: React.ReactNode;
  value: number | null | undefined;
  onChange: (v: number) => void;
  suffix?: string;
  min?: number;
  max?: number;
  step?: number;
}) {
  return (
    <Row label={label} hint={hint} htmlFor={id}>
      <Input
        id={id}
        type="number"
        inputMode="decimal"
        min={min}
        max={max}
        step={step}
        value={value ?? ''}
        onChange={(e) => onChange(e.target.value === '' ? 0 : Number(e.target.value))}
        className="h-9 w-24 text-right"
      />
      {suffix && <span className="w-12 text-xs text-muted-foreground">{suffix}</span>}
    </Row>
  );
}

export function Segmented<T extends string | number>({
  value,
  onChange,
  options,
  label,
}: {
  value: T;
  onChange: (v: T) => void;
  options: { value: T; label: string }[];
  label: string;
}) {
  return (
    <div role="radiogroup" aria-label={label} className="flex rounded-lg bg-secondary p-0.5">
      {options.map((o) => (
        <button
          key={String(o.value)}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          onClick={() => onChange(o.value)}
          className={cn(
            'h-8 rounded-md px-2.5 text-xs font-medium text-muted-foreground',
            value === o.value && 'bg-card text-foreground shadow-sm',
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

/** Pasek "Zapisz" pod formularzem z ustawieniami na serwerze. */
export function SaveBar({
  dirty,
  saving,
  error,
  savedAt,
  onSave,
  onReset,
}: {
  dirty: boolean;
  saving: boolean;
  error?: string | null;
  savedAt?: number | null;
  onSave: () => void;
  onReset: () => void;
}) {
  return (
    <div className="flex items-center justify-end gap-2 px-1">
      <span className={cn('mr-auto text-xs', error ? 'text-destructive' : 'text-muted-foreground')} aria-live="polite">
        {error ? `Nie zapisano: ${error}` : dirty ? 'Masz niezapisane zmiany' : savedAt ? 'Zapisano' : ''}
      </span>
      {dirty && (
        <button type="button" onClick={onReset} className="h-9 rounded-lg px-3 text-sm font-medium text-muted-foreground hover:bg-secondary">
          Cofnij
        </button>
      )}
      <button
        type="button"
        onClick={onSave}
        disabled={!dirty || saving}
        className="h-9 rounded-lg bg-primary px-4 text-sm font-semibold text-primary-foreground disabled:opacity-50"
      >
        {saving ? 'Zapisuję…' : 'Zapisz'}
      </button>
    </div>
  );
}
