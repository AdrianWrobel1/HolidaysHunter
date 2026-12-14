'use client';

import { useState } from 'react';
import { Flame, Snowflake, Sun } from 'lucide-react';

import { Input } from '@/components/ui/input';
import { Switch } from '@/components/ui/switch';
import { cn } from '@/lib/utils';
import type { FlightPrefs, UserPreferences, WeatherPrefs } from '@/types/api';

const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v));

function Labeled({ label, children, className }: { label: string; children: React.ReactNode; className?: string }) {
  return (
    <label className={cn('flex flex-col gap-1 text-xs text-muted-foreground', className)}>
      {label}
      {children}
    </label>
  );
}

/** Dorośli, dzieci i wiek każdego dziecka (biura liczą cenę dziecka po wieku). */
export function PartyEditor({ p, set }: { p: UserPreferences; set: (patch: Partial<UserPreferences>) => void }) {
  const setChildren = (n: number) => {
    const children = clamp(n, 0, 9);
    const ages = [...p.child_ages.slice(0, children)];
    while (ages.length < children) ages.push(7);
    set({ children, child_ages: ages, child_birth_dates: p.child_birth_dates.slice(0, children) });
  };
  // Pola trzymają swoje miejsce (puste też); do zapisu idą tylko wypełnione daty.
  const [birthSlots, setBirthSlots] = useState<string[]>(() => [...p.child_birth_dates]);
  // gdy zapisane daty przyszły z serwera później (albo zmieniły się gdzie indziej), pokaż je
  const slots = birthSlots.filter(Boolean).join() === p.child_birth_dates.join() ? birthSlots : p.child_birth_dates;
  const births = Array.from({ length: p.children }, (_, j) => slots[j] ?? '');
  const setBirth = (i: number, value: string) => {
    const next = [...births];
    next[i] = value;
    setBirthSlots(next);
    set({ child_birth_dates: next.filter(Boolean) });
  };
  return (
    <div className="flex flex-col gap-3">
      <div className="grid max-w-xs grid-cols-2 gap-2">
        <Labeled label="Dorośli">
          <Input type="number" min={1} max={9} value={p.adults} onChange={(e) => set({ adults: clamp(Number(e.target.value) || 1, 1, 9) })} />
        </Labeled>
        <Labeled label="Dzieci">
          <Input type="number" min={0} max={9} value={p.children} onChange={(e) => setChildren(Number(e.target.value) || 0)} />
        </Labeled>
      </div>
      {p.children > 0 && (
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-semibold text-muted-foreground">Wiek dzieci w dniu wyjazdu</span>
          <div className="flex flex-wrap gap-2">
            {Array.from({ length: p.children }, (_, i) => (
              <Labeled key={i} label={`Dziecko ${i + 1}`} className="w-24">
                <Input
                  type="number"
                  min={0}
                  max={17}
                  value={p.child_ages[i] ?? 7}
                  onChange={(e) => {
                    const ages = Array.from({ length: p.children }, (_, j) => p.child_ages[j] ?? 7);
                    ages[i] = clamp(Number(e.target.value) || 0, 0, 17);
                    set({ child_ages: ages });
                  }}
                />
              </Labeled>
            ))}
          </div>
          <span className="mt-1 text-xs font-semibold text-muted-foreground">Daty urodzenia (opcjonalnie, dla dokładnej ceny)</span>
          <div className="flex flex-wrap gap-2">
            {births.map((b, i) => (
              <Labeled key={i} label={`Dziecko ${i + 1}`} className="w-40">
                <Input type="date" value={b} onChange={(e) => setBirth(i, e.target.value)} />
              </Labeled>
            ))}
          </div>
        </div>
      )}
      {(p.children > 0 || p.adults !== 2) && (
        <label className="flex max-w-md items-start gap-3 text-sm">
          <Switch checked={p.family_pricing} onCheckedChange={(v) => set({ family_pricing: v })} />
          <span>
            Pobieraj ceny dla mojej rodziny
            <span className="block text-xs text-muted-foreground">
              ITAKA, Rainbow, TUI, Exim, Grecos i Anex liczą cenę z wieku dzieci, więc „Okazje” pokażą kwotę za całą rodzinę. Wakacje.pl blokuje automatyczne pobieranie, więc tam tylko ceny dla 2 dorosłych.
            </span>
          </span>
        </label>
      )}
    </div>
  );
}

const HEAT = [
  { v: 'low' as const, label: 'Źle znoszę upał', icon: Snowflake },
  { v: 'medium' as const, label: 'Ciepło OK, upał męczy', icon: Sun },
  { v: 'high' as const, label: 'Im goręcej, tym lepiej', icon: Flame },
];

const PRESETS: { label: string; w: Partial<WeatherPrefs> }[] = [
  { label: 'Przyjemnie ciepło (22–27°C)', w: { air_min: 22, air_max: 27, heat_tolerance: 'low' } },
  { label: 'Ciepło (25–30°C)', w: { air_min: 25, air_max: 30, heat_tolerance: 'medium' } },
  { label: 'Upał (29–36°C)', w: { air_min: 29, air_max: 36, heat_tolerance: 'high' } },
];

/** Jaką pogodę lubisz. Na tej podstawie oceniamy pogodę w ofertach i porównaniu. */
export function WeatherEditor({ w, set }: { w: WeatherPrefs; set: (w: WeatherPrefs) => void }) {
  const patch = (x: Partial<WeatherPrefs>) => set({ ...w, ...x });
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap gap-2">
        {PRESETS.map((pr) => {
          const on = pr.w.air_min === w.air_min && pr.w.air_max === w.air_max;
          return (
            <button
              key={pr.label}
              type="button"
              aria-pressed={on}
              onClick={() => patch(pr.w)}
              className={cn('rounded-full border px-3 py-1.5 text-sm', on ? 'border-foreground bg-foreground text-background' : 'border-input hover:bg-secondary')}
            >
              {pr.label}
            </button>
          );
        })}
      </div>
      <div className="grid max-w-md grid-cols-3 gap-2">
        <Labeled label="Powietrze od (°C)">
          <Input type="number" min={0} max={45} value={w.air_min} onChange={(e) => patch({ air_min: clamp(Number(e.target.value) || 0, 0, 45) })} />
        </Labeled>
        <Labeled label="do (°C)">
          <Input type="number" min={0} max={50} value={w.air_max} onChange={(e) => patch({ air_max: clamp(Number(e.target.value) || 0, 0, 50) })} />
        </Labeled>
        <Labeled label="Morze min. (°C)">
          <Input
            type="number"
            min={0}
            max={35}
            value={w.sea_min ?? ''}
            placeholder="obojętne"
            onChange={(e) => patch({ sea_min: e.target.value === '' ? null : clamp(Number(e.target.value), 0, 35) })}
          />
        </Labeled>
      </div>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
        {HEAT.map((h) => (
          <button
            key={h.v}
            type="button"
            aria-pressed={w.heat_tolerance === h.v}
            onClick={() => patch({ heat_tolerance: h.v })}
            className={cn(
              'flex items-center gap-2 rounded-xl border px-3 py-2.5 text-sm font-medium',
              w.heat_tolerance === h.v ? 'border-foreground bg-foreground text-background' : 'border-input hover:bg-secondary',
            )}
          >
            <h.icon className="size-4" aria-hidden="true" />
            {h.label}
          </button>
        ))}
      </div>
      <label className="flex items-center justify-between gap-3 text-sm">
        Deszcz psuje mi wyjazd
        <Switch checked={w.rain_matters} onCheckedChange={(v) => patch({ rain_matters: v })} />
      </label>
      <p className="text-xs text-muted-foreground">
        Temperatura w Twoim przedziale = 100 pkt. Każdy stopień ponad górną granicę odejmuje tym więcej, im gorzej znosisz upał; zimniej niż chcesz, zimne morze i
        dużo deszczu też obniżają ocenę.
      </p>
    </div>
  );
}

/** Godziny lotów, które zabierają dzień urlopu, i transfer do hotelu. */
export function FlightEditor({ f, set }: { f: FlightPrefs; set: (f: FlightPrefs) => void }) {
  const patch = (x: Partial<FlightPrefs>) => set({ ...f, ...x });
  return (
    <div className="flex flex-col gap-3">
      <div className="grid max-w-md grid-cols-3 gap-2">
        <Labeled label="Wylot najpóźniej">
          <Input type="time" value={f.latest_good_outbound} onChange={(e) => e.target.value && patch({ latest_good_outbound: e.target.value })} />
        </Labeled>
        <Labeled label="Powrót najwcześniej">
          <Input type="time" value={f.earliest_good_return} onChange={(e) => e.target.value && patch({ earliest_good_return: e.target.value })} />
        </Labeled>
        <Labeled label="Transfer (godz.)">
          <Input type="number" min={0} max={8} step={0.5} value={f.transfer_hours} onChange={(e) => patch({ transfer_hours: clamp(Number(e.target.value) || 0, 0, 8) })} />
        </Labeled>
      </div>
      <label className="flex items-center justify-between gap-3 text-sm">
        Unikam lotów w nocy (22:00–6:00)
        <Switch checked={f.avoid_night_flights} onCheckedChange={(v) => patch({ avoid_night_flights: v })} />
      </label>
      <p className="text-xs text-muted-foreground">
        Oferty z późniejszym wylotem lub wcześniejszym powrotem dostaną ostrzeżenie z zegarem. Godziny lotów podaje na razie tylko TUI.
      </p>
    </div>
  );
}
