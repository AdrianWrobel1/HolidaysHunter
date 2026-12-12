'use client';

import { useSyncExternalStore } from 'react';
import { Smartphone } from 'lucide-react';

const subscribe = () => () => {};

/** Jak otworzyć aplikację na telefonie i dodać ją do ekranu głównego. */
export function PhoneAccess() {
  const origin = useSyncExternalStore(subscribe, () => window.location.origin, () => '');
  const isLocal = /localhost|127\.0\.0\.1/.test(origin);

  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4 text-sm">
      <div className="flex items-center gap-2 font-semibold">
        <Smartphone className="size-4 text-primary" aria-hidden="true" />
        Otwórz na telefonie
      </div>
      <ol className="flex list-decimal flex-col gap-1.5 pl-5 text-foreground/80">
        <li>Telefon i komputer muszą być w tej samej sieci Wi-Fi.</li>
        <li>
          Na komputerze uruchom <code className="rounded bg-secondary px-1">scripts\telefon.ps1</code> (prawy przycisk → Uruchom w PowerShell). Pokaże
          adres w stylu <code className="rounded bg-secondary px-1">http://192.168.1.23:3000</code> i otworzy port w zaporze Windows.
        </li>
        <li>Wpisz ten adres w przeglądarce telefonu.</li>
        <li>
          Dodaj do ekranu głównego: Android (Chrome) menu ⋮ → „Dodaj do ekranu głównego”, iPhone (Safari) przycisk Udostępnij → „Do ekranu
          początkowego”. Aplikacja otworzy się wtedy na pełnym ekranie, bez paska przeglądarki.
        </li>
      </ol>
      <p className="text-xs text-muted-foreground">
        {isLocal
          ? 'Teraz otwierasz aplikację przez localhost, który działa tylko na tym komputerze.'
          : `Teraz otwierasz aplikację pod adresem ${origin}.`}{' '}
        Poza domem (np. na wakacjach) najprościej użyć darmowego Tailscale na komputerze i telefonie. Instrukcja jest w README, w sekcji „Na telefonie”.
      </p>
    </div>
  );
}
