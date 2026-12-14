'use client';

import Link from 'next/link';
import { usePathname, useRouter } from 'next/navigation';
import { useEffect, useState, useSyncExternalStore } from 'react';
import { BadgePercent, Building2, CalendarDays, Clock, EyeOff, Heart, Search, Sparkles, X } from 'lucide-react';

import { Button } from '@/components/ui/button';
import { useUserPreferences } from '@/lib/value';

export const TUTORIAL = [
  { icon: Search, title: 'Szukaj', text: 'Wszystkie oferty z Itaki, TUI, Rainbow, Wakacje.pl, Exim Tours, Grecosa i Anex Tour w jednym miejscu. Filtry działają naprawdę: noce, lotnisko i ocena nie są „sugestią”.' },
  { icon: BadgePercent, title: 'Wartość okazji', text: 'Zielone −30% znaczy: o tyle taniej niż zwykle kosztują podobne oferty (ten sam kraj, termin, długość, standard). Bez tej liczby nie ma okazji, jest tylko cena.' },
  { icon: Clock, title: 'Świeżość ceny', text: '„Sprawdzone 12 min temu” mówi, kiedy cena była potwierdzona u biura. Zbyt stare ceny blokujemy, żeby nie kusić czymś, czego już nie ma.' },
  { icon: Sparkles, title: 'Okazje dla Ciebie', text: 'Tylko oferty pasujące do Twojego profilu (lotniska, budżet, terminy, skład) i tańsze niż zwykle o Twój próg.' },
  { icon: Building2, title: 'Hotel i kalendarz', text: 'Jeden hotel, wszystkie terminy, lotniska i biura w jednej tabeli. Kalendarz pokazuje, którego dnia i skąd lecieć najtaniej.' },
  { icon: Heart, title: 'Obserwuj', text: 'Obserwuj ofertę, wyszukiwanie albo cały hotel. Dostaniesz znać o spadku ceny i o tym, że wyprzedany hotel wrócił.' },
  { icon: EyeOff, title: 'Czarna lista', text: 'Nie chcesz Bułgarii albo konkretnego hotelu? Ukryj go jednym kliknięciem, zniknie z wyników, Okazji i kalendarza.' },
  { icon: CalendarDays, title: 'Realny wypoczynek', text: 'Na ofercie liczymy, ile godzin naprawdę spędzisz w hotelu po odjęciu lotów i transferów, i ile kosztuje godzina wypoczynku.' },
];

export function TutorialCards({ compact = false }: { compact?: boolean }) {
  return (
    <ul className={compact ? 'grid gap-2 sm:grid-cols-2' : 'grid gap-3 sm:grid-cols-2'}>
      {TUTORIAL.map((t) => (
        <li key={t.title} className="flex gap-3 rounded-xl border border-border bg-background/60 p-3">
          <t.icon className="mt-0.5 size-5 flex-none text-primary" aria-hidden="true" />
          <div className="flex flex-col gap-0.5">
            <span className="text-sm font-semibold">{t.title}</span>
            <span className="text-xs leading-relaxed text-muted-foreground">{t.text}</span>
          </div>
        </li>
      ))}
    </ul>
  );
}

const FIRST_RUN_KEY = 'hh-first-run';

/**
 * Pierwsze uruchomienie: raz przenosi do kreatora (/start), potem pokazuje na wyszukiwarce
 * kartę „Zacznij tutaj”, dopóki kreator nie zostanie skończony albo karta zamknięta.
 */
export function FirstRunGate() {
  const { prefs, loaded } = useUserPreferences();
  const router = useRouter();
  const pathname = usePathname();
  useEffect(() => {
    if (!loaded || prefs.onboarded || pathname !== '/') return;
    if (localStorage.getItem(FIRST_RUN_KEY)) return;
    localStorage.setItem(FIRST_RUN_KEY, 'redirected');
    router.replace('/start');
  }, [loaded, prefs.onboarded, pathname, router]);
  return null;
}

const CARD_KEY = 'hh-start-card';
const subscribeCard = (cb: () => void) => {
  window.addEventListener('storage', cb);
  return () => window.removeEventListener('storage', cb);
};

export function StartCard() {
  const { prefs, loaded } = useUserPreferences();
  const closed = useSyncExternalStore(subscribeCard, () => localStorage.getItem(CARD_KEY) === 'closed', () => true);
  const [dismissed, setDismissed] = useState(false);
  const hidden = closed || dismissed;
  if (!loaded || hidden || (prefs.onboarded && prefs.tutorial_done)) return null;
  return (
    <section className="relative mb-4 flex flex-col gap-3 rounded-2xl border border-primary/30 bg-accent/60 p-4 lg:flex-row lg:items-center lg:gap-6">
      <button
        type="button"
        className="absolute right-2 top-2 flex size-8 items-center justify-center rounded-full hover:bg-background/60"
        aria-label="Zamknij"
        onClick={() => {
          localStorage.setItem(CARD_KEY, 'closed');
          setDismissed(true);
        }}
      >
        <X className="size-4" aria-hidden="true" />
      </button>
      <div className="flex flex-1 flex-col gap-1 pr-8">
        <h2 className="text-base font-bold">{prefs.display_name ? `Cześć, ${prefs.display_name}! ` : ''}Pierwszy raz tutaj?</h2>
        <p className="text-sm text-muted-foreground">
          Minuta, żeby zobaczyć, jak to działa, i kilka pytań o to, jak podróżujesz: lotniska, budżet, z kim, jaką pogodę lubisz. Potem „Okazje” pokażą tylko to, co ma dla Ciebie sens.
        </p>
      </div>
      <div className="flex gap-2">
        <Button asChild>
          <Link href="/start">{prefs.onboarded ? 'Dokończ' : 'Zacznij tutaj'}</Link>
        </Button>
        <Button asChild variant="outline">
          <Link href="/start?samouczek=1">Jak to działa</Link>
        </Button>
      </div>
    </section>
  );
}
