import { Smartphone } from 'lucide-react';

/** Jak otworzyć aplikację na telefonie (szczegóły w TELEFON.md w repozytorium). */
export function PhoneAccess() {
  return (
    <div className="flex flex-col gap-3 rounded-2xl border border-border bg-card p-4 text-sm">
      <div className="flex items-center gap-2 font-semibold">
        <Smartphone className="size-4 text-primary" aria-hidden="true" />
        Otwórz na telefonie
      </div>
      <ol className="flex list-decimal flex-col gap-1.5 pl-5 text-foreground/80">
        <li>Zainstaluj darmowy Tailscale na komputerze i telefonie, zaloguj się tym samym kontem.</li>
        <li>
          Na komputerze uruchom raz <code className="rounded bg-secondary px-1">tailscale serve --bg 3000</code>.
        </li>
        <li>Na telefonie otwórz adres https://…ts.net, który pokaże to polecenie. Działa w domu i poza domem, gdy komputer jest włączony.</li>
        <li>
          Dodaj do ekranu głównego: Android (Chrome) menu ⋮ → „Dodaj do ekranu głównego”, iPhone (Safari) Udostępnij → „Do ekranu
          początkowego”.
        </li>
      </ol>
      <p className="text-xs text-muted-foreground">Pełna instrukcja jest w pliku TELEFON.md w repozytorium.</p>
    </div>
  );
}
