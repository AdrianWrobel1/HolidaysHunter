'use client';

import { useMutation } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';
import { AlertTriangle, ArrowUpRight, Check, Plane, Sparkles } from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Card } from '@/components/ui/card';
import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { mealLabel, providerLabel } from '@/lib/format';
import { goAnywhere, zl, type AnywhereOption, type AnywhereRequest } from '@/lib/trips';
import { cn } from '@/lib/utils';
import { useUserPreferences } from '@/lib/value';

const iso = (d: Date) => d.toISOString().slice(0, 10);
const plus = (days: number) => iso(new Date(Date.now() + days * 86_400_000));
const dm = (s: string | null | undefined) => (s ? new Date(s).toLocaleDateString('pl-PL', { day: 'numeric', month: 'short' }) : '');

function Field({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <label className={cn('flex flex-col gap-1 text-xs text-muted-foreground', className)}>
      {label}
      {children}
    </label>
  );
}

function OptionCard({ o, rank }: { o: AnywhereOption; rank?: number }) {
  const isPackage = o.kind === 'package';
  return (
    <Card className="flex flex-col overflow-hidden">
      {isPackage ? (
        <OfferImage src={o.image_url ?? null} alt={o.title} className="h-36 w-full" />
      ) : (
        <div className="flex h-36 w-full items-center justify-center bg-accent text-primary">
          <Plane className="size-10" aria-hidden="true" />
        </div>
      )}
      <div className="flex flex-1 flex-col gap-3 p-4">
        <div className="flex flex-wrap items-center gap-2">
          {rank && <Badge variant="deal">#{rank}</Badge>}
          <Badge variant="neutral">{isPackage ? 'Pakiet' : 'Lot + hotel'}</Badge>
          <span className="text-xs text-muted-foreground">{o.country}</span>
        </div>
        <div>
          <h3 className="text-lg font-bold leading-tight">{o.title}</h3>
          <p className="text-[13px] text-muted-foreground">
            {o.place} · {dm(o.departure_date)}–{dm(o.return_date)} · {o.nights} nocy
            {isPackage && o.meal_type ? ` · ${mealLabel(o.meal_type)}` : ''}
            {isPackage && o.provider ? ` · ${providerLabel(o.provider)}` : ''}
          </p>
        </div>
        <div className="tabular">
          <span className="text-2xl font-bold">{zl(o.total)}</span>
          <span className="text-sm text-muted-foreground"> {isPackage ? 'za wszystkich' : 'lot, bagaż i transfer'}</span>
          {!isPackage && <div className="text-xs text-muted-foreground">+ hotel: zostaje ok. {zl(o.hotel_budget_per_night)}/noc</div>}
        </div>
        <ul className="flex flex-col gap-1 text-sm">
          {o.reasons.map((r) => (
            <li key={r} className="flex gap-2">
              <Check className="mt-0.5 size-4 flex-none text-primary" aria-hidden="true" />
              <span>{r}</span>
            </li>
          ))}
        </ul>
        {o.watch_out.length > 0 && (
          <ul className="flex flex-col gap-1 text-xs text-notice">
            {o.watch_out.map((w) => (
              <li key={w} className="flex gap-2">
                <AlertTriangle className="mt-0.5 size-3.5 flex-none" aria-hidden="true" />
                <span>{w}</span>
              </li>
            ))}
          </ul>
        )}
        {isPackage && o.diy?.status === 'ok' && (
          <p className="rounded-lg bg-secondary px-3 py-2 text-xs">
            <b>Lot + hotel samemu?</b> {o.diy.verdict_text}
          </p>
        )}
        <div className="mt-auto flex flex-wrap gap-2 pt-1">
          {isPackage ? (
            <Button asChild size="sm">
              <Link href={`/oferta/${o.offer_id}`}>Zobacz ofertę</Link>
            </Button>
          ) : (
            <>
              {o.fare?.booking_url && (
                <Button asChild size="sm">
                  <a href={o.fare.booking_url} target="_blank" rel="noopener noreferrer">
                    Lot <ArrowUpRight aria-hidden="true" />
                  </a>
                </Button>
              )}
              {o.hotel_links && (
                <Button asChild size="sm" variant="outline">
                  <a href={o.hotel_links.booking} target="_blank" rel="noopener noreferrer">
                    Hotele <ArrowUpRight aria-hidden="true" />
                  </a>
                </Button>
              )}
            </>
          )}
        </div>
      </div>
    </Card>
  );
}

export function AnywhereScreen() {
  const { prefs, loaded } = useUserPreferences();
  const [form, setForm] = useState<AnywhereRequest>({
    budget: 8000,
    budget_basis: 'total',
    date_from: plus(14),
    date_to: plus(90),
    nights_min: 6,
    nights_max: 10,
    include_flights: true,
  });
  const [touched, setTouched] = useState(false);
  // dopóki nic nie zmieniono, domyślne wartości pochodzą z Profilu
  const fromProfile: AnywhereRequest =
    touched || !loaded
      ? form
      : {
          ...form,
          budget: prefs.budget_total_max ?? (prefs.budget_pp_max ? prefs.budget_pp_max * (prefs.adults + prefs.children) : form.budget),
          date_from: prefs.date_from && prefs.date_from > form.date_from ? prefs.date_from : form.date_from,
          date_to: prefs.date_to && prefs.date_to > plus(2) ? prefs.date_to : form.date_to,
          nights_min: prefs.nights_min ?? form.nights_min,
          nights_max: prefs.nights_max ?? form.nights_max,
        };
  const set = (patch: Partial<AnywhereRequest>) => {
    setTouched(true);
    setForm({ ...fromProfile, ...patch });
  };
  const run = useMutation({ mutationFn: (body: AnywhereRequest) => goAnywhere(body) });
  const r = run.data;
  const f = fromProfile;

  return (
    <div className="flex flex-col gap-5">
      <Card className="p-4 lg:p-5">
        <form
          className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-6 lg:items-end"
          onSubmit={(e) => {
            e.preventDefault();
            run.mutate(f);
          }}
        >
          <Field label="Budżet (zł)" className="col-span-2 sm:col-span-1">
            <div className="flex gap-1">
              <Input inputMode="numeric" value={f.budget || ''} onChange={(e) => set({ budget: Number(e.target.value.replace(/[^\d]/g, '')) })} />
              <select
                value={f.budget_basis}
                onChange={(e) => set({ budget_basis: e.target.value as AnywhereRequest['budget_basis'] })}
                className="h-11 rounded-lg border border-input bg-card px-2 text-sm text-foreground"
                aria-label="Budżet na"
              >
                <option value="total">razem</option>
                <option value="per_person">na os.</option>
              </select>
            </div>
          </Field>
          <Field label="Wylot od">
            <Input type="date" value={f.date_from} min={plus(1)} onChange={(e) => set({ date_from: e.target.value })} />
          </Field>
          <Field label="Wylot do">
            <Input type="date" value={f.date_to} min={f.date_from} onChange={(e) => set({ date_to: e.target.value })} />
          </Field>
          <Field label="Noce od–do">
            <div className="flex items-center gap-1">
              <Input inputMode="numeric" value={f.nights_min} onChange={(e) => set({ nights_min: Number(e.target.value) || 1 })} />
              <span>–</span>
              <Input inputMode="numeric" value={f.nights_max} onChange={(e) => set({ nights_max: Number(e.target.value) || 1 })} />
            </div>
          </Field>
          <label className="flex h-11 items-center gap-2 text-sm">
            <Switch checked={f.include_flights} onCheckedChange={(v) => set({ include_flights: v })} />
            Też lot + hotel
          </label>
          <Button type="submit" size="lg" disabled={run.isPending || f.budget < 200} className="col-span-2 sm:col-span-1">
            <Sparkles aria-hidden="true" />
            {run.isPending ? 'Szukam…' : 'Znajdź 3 wyjazdy'}
          </Button>
        </form>
        <p className="mt-2 text-xs text-muted-foreground">
          Skład ({prefs.adults} dor.{prefs.children ? ` + ${prefs.children} dz.` : ''}) i lotniska ({prefs.home_airports.length ? prefs.home_airports.join(', ') : 'wszystkie'}) biorę z{' '}
          <Link href="/profil" className="font-semibold text-primary hover:underline">
            Profilu
          </Link>
          . Czarna lista jest uwzględniona.
        </p>
      </Card>

      {run.isError && <p className="text-sm text-destructive">{(run.error as Error).message}</p>}

      {r && (
        <>
          <p className="text-sm">{r.summary}</p>
          {r.options.length > 0 && (
            <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
              {r.options.map((o, i) => (
                <OptionCard key={(o.offer_id ?? o.title) + i} o={o} rank={i + 1} />
              ))}
            </div>
          )}
          {r.more.length > 0 && (
            <section className="flex flex-col gap-3">
              <h2 className="text-[15px] font-semibold">Inne pomysły</h2>
              <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-3">
                {r.more.map((o, i) => (
                  <OptionCard key={(o.offer_id ?? o.title) + 'm' + i} o={o} />
                ))}
              </div>
            </section>
          )}
          <ul className="text-xs text-muted-foreground">
            {r.notes.map((n) => (
              <li key={n}>{n}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
