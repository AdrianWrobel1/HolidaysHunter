'use client';

import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import Link from 'next/link';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { Heart, Link2, Plus, Sparkles, Trophy, Users } from 'lucide-react';

import { OfferImage } from '@/components/offers/OfferImage';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { createPlan, listPlans, type PlanSummary } from '@/lib/together';
import { cn } from '@/lib/utils';
import { useUserPreferences } from '@/lib/value';

function PlanCard({ p }: { p: PlanSummary }) {
  return (
    <Link href={`/wspolnie/${p.id}`} className="flex flex-col overflow-hidden rounded-2xl border border-border bg-card transition-shadow hover:shadow-md">
      <OfferImage src={p.cover_image} alt="" className="aspect-[16/7] w-full" />
      <div className="flex flex-1 flex-col gap-1.5 p-4">
        <div className="flex items-center justify-between gap-2">
          <h3 className="truncate font-semibold">{p.title}</h3>
          <span className={cn('flex-none rounded-full px-2 py-0.5 text-[11px] font-semibold', p.is_open ? 'bg-accent text-accent-foreground' : 'bg-secondary')}>
            {p.is_open ? 'Głosowanie trwa' : 'Zamknięte'}
          </span>
        </div>
        <p className={cn('flex items-center gap-1.5 text-sm', p.favourite.state === 'agreed' && 'font-semibold text-value')}>
          {p.favourite.state === 'agreed' && <Trophy className="size-4" aria-hidden="true" />}
          {p.favourite.headline}
        </p>
        <p className="mt-auto text-xs text-muted-foreground">
          {p.items} ofert · {p.voters} {p.voters === 1 ? 'osoba głosowała' : 'osób głosowało'}
        </p>
      </div>
    </Link>
  );
}

export function PlansScreen() {
  const router = useRouter();
  const qc = useQueryClient();
  const { prefs } = useUserPreferences();
  const plans = useQuery({ queryKey: ['together'], queryFn: listPlans });
  const [title, setTitle] = useState('');
  const create = useMutation({
    mutationFn: () => createPlan({ title: title.trim() || 'Nasze wakacje', owner_name: prefs.display_name || undefined }),
    onSuccess: (p) => {
      qc.invalidateQueries({ queryKey: ['together'] });
      router.push(`/wspolnie/${p.id}`);
    },
  });

  return (
    <div className="flex flex-col gap-6">
      <section className="grid gap-4 rounded-2xl border border-primary/30 bg-accent/60 p-5 lg:grid-cols-[1fr_380px] lg:items-center">
        <div className="flex flex-col gap-3">
          <h2 className="text-lg font-bold">Jak to działa</h2>
          <ol className="grid gap-2 text-sm sm:grid-cols-3">
            <li className="flex gap-2">
              <Heart className="mt-0.5 size-4 flex-none text-primary" aria-hidden="true" /> Dodaj kilka ofert, między którymi się wahasz.
            </li>
            <li className="flex gap-2">
              <Link2 className="mt-0.5 size-4 flex-none text-primary" aria-hidden="true" /> Wyślij link żonie lub znajomym — bez logowania.
            </li>
            <li className="flex gap-2">
              <Users className="mt-0.5 size-4 flex-none text-primary" aria-hidden="true" /> Każdy daje 👍, 👎 albo ❤️, a Ty widzisz wspólnego faworyta.
            </li>
          </ol>
          <p className="text-xs text-muted-foreground">
            Ceny odświeżają się same, a gdy ktoś skończy głosować, dostaniesz wiadomość na Telegramie. Oferty możesz też dodać prosto z{' '}
            <Link href="/odkrywaj" className="font-semibold text-primary hover:underline">
              Odkrywaj
            </Link>{' '}
            albo przyciskiem „Wybierzmy razem” na stronie oferty.
          </p>
        </div>
        <form
          className="flex flex-col gap-2 rounded-xl bg-card p-4"
          onSubmit={(e) => {
            e.preventDefault();
            create.mutate();
          }}
        >
          <label htmlFor="plan-title" className="text-sm font-semibold">
            Nowy wspólny wybór
          </label>
          <Input id="plan-title" value={title} onChange={(e) => setTitle(e.target.value)} placeholder="np. Grecja w lipcu" maxLength={120} />
          <Button type="submit" disabled={create.isPending}>
            <Plus /> Utwórz i dodaj oferty
          </Button>
          {create.error && <p className="text-sm text-destructive">{(create.error as Error).message}</p>}
        </form>
      </section>

      {plans.isPending ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <div key={i} className="h-60 animate-pulse rounded-2xl bg-card" />
          ))}
        </div>
      ) : plans.data?.length ? (
        <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-3">
          {plans.data.map((p) => (
            <PlanCard key={p.id} p={p} />
          ))}
        </div>
      ) : (
        <div className="flex flex-col items-center gap-2 rounded-2xl border border-dashed border-border p-10 text-center text-sm text-muted-foreground">
          <Sparkles className="size-6 text-primary" aria-hidden="true" />
          Nie masz jeszcze żadnego wspólnego wyboru.
        </div>
      )}
    </div>
  );
}
