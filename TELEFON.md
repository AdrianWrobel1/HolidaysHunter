# HolidaysHunter na telefonie

Na telefonie wystarczy wpisać link (bez instalowania czegokolwiek):

**https://desktop-mesqhgp.tailaa37bc.ts.net:8443**

i zalogować się hasłem `APP_PASSWORD` z pliku `backend/.env`. Logowanie trzyma 30 dni.

Aplikacja dalej działa na tym komputerze. Link wystawia ją do internetu przez
**Tailscale Funnel** (z kłódką HTTPS), dlatego hasło jest obowiązkowe
(`AUTH_DISABLED=false`, `APP_PASSWORD=...` w `backend/.env`).

Warunek: komputer musi być włączony (nie uśpiony), Docker i Tailscale uruchomione.

## Zainstaluj jak apkę

- **Android (Chrome):** menu ⋮ → „Zainstaluj aplikację” / „Dodaj do ekranu głównego”.
- **iPhone (Safari):** przycisk Udostępnij → „Do ekranu początkowego”.

## Jak to jest ustawione (na komputerze)

```powershell
tailscale funnel --bg --https=8443 3000
```

Port 8443, bo główny adres (`:443`) Funnela zajmuje już inna aplikacja (port 8010).
Ustawienie zostaje zapamiętane także po restarcie komputera.

## Gdy nie działa

- `tailscale funnel status` powinno pokazać `https://...ts.net:8443` → `http://127.0.0.1:3000`.
  Jeśli nie, wpisz znów komendę z sekcji wyżej.
- **Na komputerze działa http://localhost:3000?** Jeśli nie, problem jest w Dockerze.
- **Zmiana hasła:** zmień `APP_PASSWORD` w `backend/.env` i uruchom
  `docker compose -f docker-compose.prod.yml up -d` (wszyscy zostaną wylogowani).
- **Wyłączyć dostęp z internetu:** `tailscale funnel --https=8443 off`.

## Później: bez włączonego komputera

Żeby aplikacja działała przy wyłączonym komputerze, trzeba ją przenieść na serwer
w chmurze (np. darmowy plan) z tym samym `APP_PASSWORD`.
