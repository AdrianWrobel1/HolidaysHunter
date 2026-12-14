'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useState } from 'react';
import { Check, Plus, Users } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Sheet, SheetContent, SheetDescription, SheetTitle } from '@/components/ui/sheet';
import { addPlanItem, createPlan, listPlans } from '@/lib/together';
import { cn } from '@/lib/utils';
import { useUserPreferences } from '@/lib/value';

/** „Wybierzmy razem”: dodaj ofertę do wspólnego wyboru (istniejącego albo nowego). */
export function AddToPlanButton({ offerId, hotelName, className, size = 'sm' }: { offerId: string; hotelName?: string; className?: string; size?: 'sm' | 'default' }) {
  const [open, setOpen] = useState(false);
  const qc = useQueryClient();
  const { prefs } = useUserPreferences();
  const plans = useQuery({ queryKey: ['together'], queryFn: listPlans });
  const [title, setTitle] = useState('');
  const inAny = plans.data?.some((p) => p.offer_ids.includes(offerId)) ?? false;
  const done = () => qc.invalidateQueries({ queryKey: ['together'] });
  const add = useMutation({ mutationFn: (planId: string) => addPlanItem(planId, offerId), onSuccess: done });
  const create = useMutation({
    mutationFn: () => createPlan({ title: title.trim() || hotelName || 'Nasze wakacje', owner_name: prefs.display_name || undefined, offer_ids: [offerId] }),
    onSuccess: done,
  });
  const open_ = plans.data?.filter((p) => p.is_open) ?? [];
  return (
    <>
      <Button variant={inAny ? 'secondary' : 'outline'} size={size} className={className} onClick={() => setOpen(true)}>
        <Users className={cn(inAny && 'text-primary')} aria-hidden="true" />
        {inAny ? 'We wspólnym wyborze' : 'Wybierzmy razem'}
      </Button>
      <Sheet open={open} onOpenChange={setOpen}>
        <SheetContent>
          <div className="flex flex-col gap-3 overflow-y-auto p-5">
            <SheetTitle>Wybierzmy razem</SheetTitle>
            <SheetDescription>Dodaj tę ofertę do wspólnego wyboru, wyślij link i niech każdy zagłosuje.</SheetDescription>
            {open_.length > 0 && (
              <ul className="flex flex-col gap-2">
                {open_.map((p) => {
                  const has = p.offer_ids.includes(offerId);
                  return (
                    <li key={p.id} className="flex items-center justify-between gap-2 rounded-xl border border-border p-3">
                      <div className="min-w-0">
                        <p className="truncate text-sm font-semibold">{p.title}</p>
                        <p className="text-xs text-muted-foreground">
                          {p.items} ofert · {p.voters} głosujących
                        </p>
                      </div>
                      {has ? (
                        <Button size="sm" variant="secondary" asChild>
                          <Link href={`/wspolnie/${p.id}`}>
                            <Check /> Otwórz
                          </Link>
                        </Button>
                      ) : (
                        <Button size="sm" onClick={() => add.mutate(p.id)} disabled={add.isPending}>
                          <Plus /> Dodaj
                        </Button>
                      )}
                    </li>
                  );
                })}
              </ul>
            )}
            <form
              className="flex flex-col gap-2 rounded-xl bg-secondary/60 p-3"
              onSubmit={(e) => {
                e.preventDefault();
                create.mutate();
              }}
            >
              <label className="text-sm font-semibold" htmlFor="new-plan-title">
                Nowy wybór z tą ofertą
              </label>
              <div className="flex gap-2">
                <Input id="new-plan-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="np. Wakacje 2027" maxLength={120} />
                <Button type="submit" disabled={create.isPending} className="h-11">
                  Utwórz
                </Button>
              </div>
            </form>
            {create.data && (
              <Link href={`/wspolnie/${create.data.id}`} className="text-sm font-semibold text-primary hover:underline">
                Gotowe — otwórz „{create.data.title}” i wyślij link →
              </Link>
            )}
            {(add.error || create.error) && <p className="text-sm text-destructive">{((add.error || create.error) as Error).message}</p>}
          </div>
        </SheetContent>
      </Sheet>
    </>
  );
}
