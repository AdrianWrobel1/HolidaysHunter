'use client';

import { useQuery } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import { useState } from 'react';
import { ArrowLeft, ArrowRight, Baby, Check, Heart, User, Users } from 'lucide-react';

import { DateRangeSlider } from '@/components/search/DateRangeSlider';
import { CountryPicker } from '@/components/search/CountryPicker';
import { Button } from '@/components/ui/button';
import { Chip } from '@/components/ui/chip';
import { Input } from '@/components/ui/input';
import { fetchFilterOptions } from '@/lib/api';
import { formatPrice, mealLabel } from '@/lib/format';
import { cn } from '@/lib/utils';
import { useUserPreferences } from '@/lib/value';
import { PartyEditor, WeatherEditor } from '@/components/profile/PrefEditors';
import { TutorialCards } from './Tutorial';
import type { UserPreferences } from '@/types/api';

const FALLBACK_AIRPORTS = ['Warszawa', 'Katowice', 'Kraków', 'Gdańsk', 'Wrocław', 'Poznań', 'Łódź', 'Rzeszów', 'Lublin', 'Bydgoszcz', 'Szczecin', 'Warszawa-Modlin'];
const BUDGETS = [1500, 2000, 2500, 3000, 4000, 5000];
const NIGHTS = [
  { label: 'Krótko (3–5)', min: 3, max: 5 },
  { label: 'Tydzień (7–8)', min: 7, max: 8 },
  { label: '10–11 nocy', min: 10, max: 11 },
  { label: 'Dwa tygodnie', min: 13, max: 15 },
  { label: 'Obojętne', min: null, max: null },
];
const WHO = [
  { key: 'solo', label: 'Sam / sama', icon: User, adults: 1, children: 0 },
  { key: 'couple', label: 'We dwoje', icon: Heart, adults: 2, children: 0 },
  { key: 'family', label: 'Z dziećmi', icon: Baby, adults: 2, children: 1 },
  { key: 'friends', label: 'Ze znajomymi', icon: Users, adults: 4, children: 0 },
] as const;
const THRESHOLDS = [
  { v: 10, label: '10%', hint: 'więcej ofert' },
  { v: 15, label: '15%', hint: 'polecane' },
  { v: 20, label: '20%', hint: 'mniej, ale lepsze' },
  { v: 30, label: '30%', hint: 'tylko perełki' },
];

const STEPS = ['Jak to działa', 'Skąd lecisz', 'Budżet', 'Terminy', 'Z kim', 'Pogoda', 'Próg okazji'] as const;

/**
 * Kreator na start: skąd lecisz, budżet, terminy, z kim (i próg okazji).
 * Odpowiedzi trafiają na serwer i decydują, co pokazuje zakładka „Okazje”. „Szukaj” zostaje pełną listą.
 */
export function StartWizard({ tutorialOnly = false }: { tutorialOnly?: boolean }) {
  const router = useRouter();
  const { prefs: saved, loaded, save } = useUserPreferences();
  const options = useQuery({ queryKey: ['filter-options'], queryFn: fetchFilterOptions, staleTime: 10 * 60_000 });
  const [draft, setDraft] = useState<UserPreferences | null>(null);
  const [step, setStep] = useState(0);
  const p = draft ?? saved;
  const set = (patch: Partial<UserPreferences>) => setDraft({ ...p, ...patch });

  const airports = options.data?.departure_cities?.length ? options.data.departure_cities : FALLBACK_AIRPORTS;
  const who = WHO.find((w) => w.adults === p.adults && (w.key === 'family' ? p.children > 0 : p.children === 0))?.key;
  const last = step === STEPS.length - 1;

  const finish = () =>
    save.mutate({ ...p, onboarded: true, tutorial_done: true }, { onSuccess: () => router.push('/okazje') });

  if (tutorialOnly) {
    // zapisujemy cały profil, więc najpierw musi być wczytany (inaczej nadpisalibyśmy go domyślnymi)
    return (
      <div className="mx-auto flex max-w-3xl flex-col gap-5">
        <TutorialCards />
        <div className="flex flex-wrap gap-2">
          <Button
            disabled={!loaded || save.isPending}
            onClick={() => loaded && save.mutate({ ...p, tutorial_done: true }, { onSuccess: () => router.push(p.onboarded ? '/okazje' : '/start') })}
          >
            <Check aria-hidden="true" />
            {p.onboarded ? 'Jasne, pokaż okazje' : 'Jasne, przejdź do pytań'}
          </Button>
        </div>
      </div>
    );
  }

  if (!loaded && !draft) return <div className="h-80 animate-pulse rounded-2xl border border-border bg-card" aria-label="Ładowanie" />;

  return (
    <div className="mx-auto flex max-w-2xl flex-col gap-5">
      <ol className="flex gap-1.5" aria-label="Kroki kreatora">
        {STEPS.map((s, i) => (
          <li key={s} className="flex-1">
            <button
              type="button"
              onClick={() => setStep(i)}
              aria-current={i === step ? 'step' : undefined}
              className={cn('h-1.5 w-full rounded-full', i <= step ? 'bg-primary' : 'bg-secondary')}
            >
              <span className="sr-only">
                Krok {i + 1}: {s}
              </span>
            </button>
          </li>
        ))}
      </ol>

      <section className="flex min-h-[340px] flex-col gap-4 rounded-2xl border border-border bg-card p-5 lg:p-7">
        <p className="text-xs font-semibold text-muted-foreground">
          Krok {step + 1} z {STEPS.length}
        </p>

        {step === 0 && (
          <>
            <h2 className="text-xl font-bold">Jak działa HolidaysHunter</h2>
            <p className="text-sm text-muted-foreground">
              Zbieramy oferty z biur, liczymy, ile zwykle kosztują podobne wyjazdy, i pokazujemy, co jest naprawdę tańsze. Najważniejsze rzeczy w skrócie:
            </p>
            <TutorialCards compact />
          </>
        )}

        {step === 1 && (
          <>
            <h2 className="text-xl font-bold">Skąd możesz lecieć?</h2>
            <p className="text-sm text-muted-foreground">Zaznacz wszystkie lotniska, z których realnie polecisz. Oferty z innych dostaną ikonkę ostrzeżenia.</p>
            <div className="flex flex-wrap gap-2">
              {airports.map((a) => (
                <Chip
                  key={a}
                  selected={p.home_airports.includes(a)}
                  onClick={() => set({ home_airports: p.home_airports.includes(a) ? p.home_airports.filter((x) => x !== a) : [...p.home_airports, a] })}
                >
                  {a}
                </Chip>
              ))}
            </div>
          </>
        )}

        {step === 2 && (
          <>
            <h2 className="text-xl font-bold">Ile maksymalnie za osobę?</h2>
            <p className="text-sm text-muted-foreground">Cała wycieczka (lot + hotel) na jedną osobę.</p>
            <div className="flex flex-wrap gap-2">
              {BUDGETS.map((b) => (
                <Chip key={b} selected={p.budget_pp_max === b} onClick={() => set({ budget_pp_max: p.budget_pp_max === b ? null : b })}>
                  do {formatPrice(b)}
                </Chip>
              ))}
              <Chip selected={p.budget_pp_max === null} onClick={() => set({ budget_pp_max: null })}>
                Bez limitu
              </Chip>
            </div>
            <label className="flex max-w-56 flex-col gap-1 text-xs text-muted-foreground">
              Albo wpisz kwotę (zł)
              <Input
                type="number"
                inputMode="numeric"
                min={0}
                step={100}
                value={p.budget_pp_max ?? ''}
                onChange={(e) => set({ budget_pp_max: e.target.value ? Math.max(0, Number(e.target.value)) : null })}
              />
            </label>
            <label className="flex max-w-56 flex-col gap-1 text-xs text-muted-foreground">
              Budżet na cały wyjazd, dla wszystkich (zł, opcjonalnie)
              <Input
                type="number"
                inputMode="numeric"
                min={0}
                step={500}
                value={p.budget_total_max ?? ''}
                placeholder="bez limitu"
                onChange={(e) => set({ budget_total_max: e.target.value ? Math.max(0, Number(e.target.value)) : null })}
              />
            </label>
          </>
        )}

        {step === 3 && (
          <>
            <h2 className="text-xl font-bold">Kiedy i na ile?</h2>
            <p className="text-sm text-muted-foreground">Przesuń uchwyty: najwcześniejszy i najpóźniejszy dzień wylotu.</p>
            <DateRangeSlider
              from={p.date_from ?? undefined}
              to={p.date_to ?? undefined}
              onChange={(from, to) => set({ date_from: from ?? null, date_to: to ?? null })}
            />
            <div className="flex flex-wrap gap-2 pt-2">
              {NIGHTS.map((n) => (
                <Chip key={n.label} selected={p.nights_min === n.min && p.nights_max === n.max} onClick={() => set({ nights_min: n.min, nights_max: n.max })}>
                  {n.label}
                </Chip>
              ))}
            </div>
          </>
        )}

        {step === 4 && (
          <>
            <h2 className="text-xl font-bold">Z kim jedziesz?</h2>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {WHO.map((w) => (
                <button
                  key={w.key}
                  type="button"
                  aria-pressed={who === w.key}
                  onClick={() => set({ adults: w.adults, children: w.children, child_ages: Array.from({ length: w.children }, (_, i) => p.child_ages[i] ?? 7) })}
                  className={cn(
                    'flex flex-col items-center gap-2 rounded-xl border px-3 py-4 text-sm font-semibold',
                    who === w.key ? 'border-foreground bg-foreground text-background' : 'border-input hover:bg-secondary',
                  )}
                >
                  <w.icon className="size-5" aria-hidden="true" />
                  {w.label}
                </button>
              ))}
            </div>
            <PartyEditor p={p} set={set} />
            <p className="text-xs text-muted-foreground">
              Ceny za osobę zależą od składu, więc „Okazje” pokażą oferty dokładnie dla {p.adults} dor.{p.children ? ` + ${p.children} dzieci` : ''}. Jeśli
              import nie szuka takiego składu, ustaw go w Ustawieniach → Import.
            </p>
          </>
        )}

        {step === 5 && (
          <>
            <h2 className="text-xl font-bold">Jaką pogodę lubisz?</h2>
            <p className="text-sm text-muted-foreground">Nie każdy chce 40°C. Pogodę w ofertach i porównaniu ocenimy według Ciebie, a nie „im cieplej, tym lepiej”.</p>
            <WeatherEditor w={p.weather} set={(weather) => set({ weather })} />
          </>
        )}

        {step === 6 && (
          <>
            <h2 className="text-xl font-bold">Od ilu procent to dla Ciebie okazja?</h2>
            <p className="text-sm text-muted-foreground">„Okazje” pokażą tylko oferty o co najmniej tyle tańsze niż zwykle (mediana podobnych ofert).</p>
            <div className="grid grid-cols-2 gap-2 sm:grid-cols-4">
              {THRESHOLDS.map((t) => (
                <button
                  key={t.v}
                  type="button"
                  aria-pressed={p.min_value_pct === t.v}
                  onClick={() => set({ min_value_pct: t.v })}
                  className={cn(
                    'flex flex-col items-center rounded-xl border px-3 py-3',
                    p.min_value_pct === t.v ? 'border-foreground bg-foreground text-background' : 'border-input hover:bg-secondary',
                  )}
                >
                  <span className="text-2xl font-extrabold">−{t.label}</span>
                  <span className="text-xs opacity-75">{t.hint}</span>
                </button>
              ))}
            </div>
            <details className="rounded-xl border border-border p-3 text-sm">
              <summary className="cursor-pointer font-semibold">Więcej (opcjonalnie): kraje, wyżywienie, ważność ceny</summary>
              <div className="mt-3 flex flex-col gap-4">
                <div className="flex flex-col gap-1.5">
                  <span className="text-xs font-semibold text-muted-foreground">Tylko te kraje (puste = wszystkie)</span>
                  <CountryPicker
                    options={options.data?.countries ?? []}
                    counts={options.data?.country_counts}
                    selected={p.countries}
                    onChange={(countries) => set({ countries })}
                  />
                </div>
                <div className="flex flex-col gap-1.5">
                  <span className="text-xs font-semibold text-muted-foreground">Wyżywienie (puste = każde)</span>
                  <div className="flex flex-wrap gap-1.5">
                    {(options.data?.meal_types ?? ['all_inclusive', 'half_board', 'bed_and_breakfast']).filter((m) => m !== 'unknown').map((m) => (
                      <Chip key={m} className="h-8 text-xs" selected={p.meals.includes(m)} onClick={() => set({ meals: p.meals.includes(m) ? p.meals.filter((x) => x !== m) : [...p.meals, m] })}>
                        {mealLabel(m)}
                      </Chip>
                    ))}
                  </div>
                </div>
                <label className="flex max-w-xs flex-col gap-1 text-xs text-muted-foreground">
                  Blokuj ceny starsze niż (godz.)
                  <Input
                    type="number"
                    min={1}
                    max={168}
                    value={p.max_price_age_hours}
                    onChange={(e) => set({ max_price_age_hours: Math.min(168, Math.max(1, Number(e.target.value) || 6)) })}
                  />
                </label>
              </div>
            </details>
          </>
        )}
      </section>

      {save.isError && (
        <p role="alert" className="text-sm text-destructive">
          Nie udało się zapisać. Sprawdź, czy serwer działa, i spróbuj ponownie.
        </p>
      )}
      <div className="flex items-center justify-between gap-3">
        <Button variant="ghost" onClick={() => setStep((s) => Math.max(0, s - 1))} disabled={step === 0}>
          <ArrowLeft aria-hidden="true" />
          Wstecz
        </Button>
        {last ? (
          <Button onClick={finish} disabled={save.isPending}>
            <Check aria-hidden="true" />
            {save.isPending ? 'Zapisuję…' : 'Pokaż moje okazje'}
          </Button>
        ) : (
          <Button onClick={() => setStep((s) => s + 1)}>
            Dalej
            <ArrowRight aria-hidden="true" />
          </Button>
        )}
      </div>
    </div>
  );
}
